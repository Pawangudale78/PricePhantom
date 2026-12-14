
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote_plus, unquote, urlencode, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

try:
    from curl_cffi import requests as curl_requests  # type: ignore

    HAS_CURL_CFFI = True
except ImportError:  # pragma: no cover - fallback when curl_cffi is absent
    curl_requests = None
    HAS_CURL_CFFI = False

import requests as std_requests

logger = logging.getLogger(__name__)

IMPERSONATE_PROFILES: Tuple[str, ...] = ("chrome131", "chrome124", "edge101")

USER_AGENTS: Dict[str, str] = {
    "chrome131": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "chrome124": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "edge101": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/101.0.4951.64 Safari/537.36 Edg/101.0.1210.53"
    ),
}

HARD_CAPTCHA_SIGNATURES: Tuple[str, ...] = (
    "validatecaptcha",
    "type the characters you see in this image",
    "sorry, we just need to make sure you're not a robot",
    "enter the characters you see below",
    "api-services-support@amazon",
)

SOFT_CAPTCHA_SIGNATURES: Tuple[str, ...] = (
    "robot check",
    "automated access",
    "cf-turnstile",
    "px-captcha",
    "recaptcha",
    "are you a human",
)

STOPWORDS = {
    "with", "and", "for", "the", "from", "new", "edition", "series", "pack",
    "combo", "offer", "emi", "free", "delivery", "best", "seller", "india",
    "warranty", "original", "latest", "online", "buy", "price", "color",
    "colour", "size", "inch", "inches", "cm", "mm", "year", "years", "by",
    "in", "on", "of", "to", "a", "an", "or", "at", "upto", "up",
}


def _clean_price_value(raw: Any) -> Optional[float]:
    """Parse a numeric price from strings like '₹1,29,990.00' or '$249.99'."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return round(val, 2) if val > 0 else None
    text = str(raw).strip()
    if not text:
        return None
    # Remove currency symbols, commas, whitespace
    cleaned = re.sub(r"[^\d.]", "", text)
    if not cleaned:
        return None
    # Handle multiple dots if malformed (keep first decimal point)
    if cleaned.count(".") > 1:
        parts = cleaned.split(".")
        cleaned = parts[0] + "." + "".join(parts[1:])
    try:
        val = float(cleaned)
        return round(val, 2) if val > 0 else None
    except ValueError:
        return None


def _detect_currency(url: str, text_hint: str = "") -> str:
    """Detect currency symbol (₹ vs $) from URL domain or scraped text."""
    hint = text_hint or ""
    if "$" in hint and "₹" not in hint:
        return "$"
    if "₹" in hint or "INR" in hint.upper() or "Rs." in hint:
        return "₹"
    host = urlparse(url).netloc.lower()
    if host.endswith("amazon.com") or "amazon.com" in host:
        return "$"
    return "₹"


def _extract_amazon_asin(url: str) -> Optional[str]:
    """Extract 10-character Amazon ASIN from a product URL."""
    patterns = (
        r"/(?:dp|gp/product|gp/aw/d|product-reviews|o/ASIN)/([A-Za-z0-9]{10})(?:[/?#]|$)",
        r"[?&](?:asin|ASIN)=([A-Za-z0-9]{10})(?:&|$)",
    )
    for pat in patterns:
        match = re.search(pat, url)
        if match:
            return match.group(1).upper()
    return None


def normalize_product_url(raw_url: str) -> str:
    """Unwrap sponsored click redirects and tracking params into canonical URLs.

    Examples:
        - Amazon /sspa/click?...&url=/dp/B0XXXX -> https://www.amazon.in/dp/B0XXXX
        - Amazon tracking URLs -> https://www.amazon.<tld>/dp/<ASIN>
        - Flipkart tracking URLs -> https://www.flipkart.com/.../p/...?pid=<PID>
    """
    url = (raw_url or "").strip()
    if not url:
        return ""
    if not re.match(r"^https?://", url, flags=re.IGNORECASE):
        url = "https://" + url

    parsed = urlparse(url)
    host = parsed.netloc.lower()

    # Unwrap Amazon sponsored click redirect (/sspa/click?...&url=...)
    if "amazon." in host and "/sspa/click" in parsed.path:
        qs = parse_qs(parsed.query)
        target = qs.get("url", [None])[0]
        if target:
            unquoted = unquote(target)
            if unquoted.startswith("/"):
                url = f"{parsed.scheme}://{parsed.netloc}{unquoted}"
            elif unquoted.startswith("http"):
                url = unquoted
            parsed = urlparse(url)
            host = parsed.netloc.lower()

    # Unwrap generic redirect query params on Flipkart or Amazon
    qs = parse_qs(parsed.query)
    if "flipkart." in host and parsed.path.startswith("/dl/") and "url" in qs:
        target = unquote(qs["url"][0])
        if target.startswith("http"):
            url = target
            parsed = urlparse(url)
            host = parsed.netloc.lower()
            qs = parse_qs(parsed.query)

    # Canonicalize Amazon URLs
    if "amazon." in host or "amzn." in host:
        asin = _extract_amazon_asin(url)
        domain = "www.amazon.com" if "amazon.com" in host else "www.amazon.in"
        if "amazon.co.uk" in host:
            domain = "www.amazon.co.uk"
        if asin:
            return f"https://{domain}/dp/{asin}"
        # Strip noisy query params even if ASIN wasn't matched (e.g., short amzn links)
        clean_qs = {k: v for k, v in qs.items() if k in {"asin", "ASIN"}}
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", urlencode(clean_qs, doseq=True), ""))

    # Canonicalize Flipkart URLs
    if "flipkart." in host:
        clean_qs: Dict[str, List[str]] = {}
        if "pid" in qs and qs["pid"]:
            clean_qs["pid"] = [qs["pid"][0]]
        if "lid" in qs and qs["lid"] and "pid" in clean_qs:
            clean_qs["lid"] = [qs["lid"][0]]
        query_str = urlencode(clean_qs, doseq=True)
        return urlunparse(("https", "www.flipkart.com", parsed.path, "", query_str, ""))

    # Generic fallback: strip common utm/tracking query params
    drop_prefixes = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "affid")
    kept = {
        k: v
        for k, v in qs.items()
        if not any(k.lower().startswith(p) for p in drop_prefixes)
    }
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", urlencode(kept, doseq=True), ""))


def parse_product_identity(url: str) -> Dict[str, str]:
    """Extract platform name, product_id, canonical_url, and currency_symbol."""
    canonical = normalize_product_url(url)
    parsed = urlparse(canonical)
    host = parsed.netloc.lower()

    if "amazon." in host or "amzn." in host:
        platform = "Amazon US" if "amazon.com" in host else "Amazon India"
        asin = _extract_amazon_asin(canonical)
        product_id = asin or re.sub(r"[^A-Za-z0-9_-]", "", parsed.path.strip("/"))[:24] or "AMZ-ITEM"
        currency = "$" if "amazon.com" in host else "₹"
        return {
            "platform": platform,
            "product_id": product_id,
            "canonical_url": canonical,
            "currency_symbol": currency,
        }

    if "flipkart." in host:
        qs = parse_qs(parsed.query)
        pid = qs.get("pid", [None])[0]
        if not pid:
            itm_match = re.search(r"/p/([a-zA-Z0-9]+)", parsed.path)
            pid = itm_match.group(1).upper() if itm_match else "FK-ITEM"
        return {
            "platform": "Flipkart",
            "product_id": str(pid).upper(),
            "canonical_url": canonical,
            "currency_symbol": "₹",
        }

    slug = re.sub(r"[^A-Za-z0-9_-]", "", parsed.path.strip("/"))[:24] or "WEB-ITEM"
    return {
        "platform": host.replace("www.", "") or "Web Store",
        "product_id": slug,
        "canonical_url": canonical,
        "currency_symbol": _detect_currency(canonical),
    }


def _is_captcha_or_block_html(html: str) -> bool:
    """Detect HTTP 200 anti-bot / CAPTCHA interstitial pages or undecoded binary bodies."""
    if not html:
        return True
    # Guard against undecoded binary/Brotli responses containing many replacement chars
    if html[:2000].count("\ufffd") > 25:
        return True
    lowered = html.lower()
    if any(sig in lowered for sig in HARD_CAPTCHA_SIGNATURES):
        return True
    # Soft signatures like 'recaptcha' appear inside normal 500KB+ e-commerce JS bundles;
    # only treat them as an interstitial block on small pages without product markers.
    if len(lowered) < 1200 and ("captcha" in lowered or "robot" in lowered):
        return True
    if len(lowered) < 60000 and any(sig in lowered for sig in SOFT_CAPTCHA_SIGNATURES):
        return True
    return False


def fetch_page_html(url: str, timeout: int = 15) -> Dict[str, Any]:
    """Fetch web page HTML rotating browser TLS impersonation profiles.

    Rotates curl_cffi impersonation across chrome131, chrome124, and edge101
    with Indian locale headers, falling back to standard requests if needed.
    """
    last_error: Optional[str] = None
    last_status = 0
    was_blocked = False

    base_headers = {
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,image/apng,*/*;q=0.8"
        ),
        "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",
        # Omit 'br' because brotli/zstd packages may not be installed in the runtime
        "Accept-Encoding": "gzip, deflate",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Upgrade-Insecure-Requests": "1",
        "Referer": "https://www.google.co.in/",
    }

    if HAS_CURL_CFFI and curl_requests is not None:
        for profile in IMPERSONATE_PROFILES:
            headers = {**base_headers, "User-Agent": USER_AGENTS[profile]}
            try:
                resp = curl_requests.get(
                    url,
                    headers=headers,
                    impersonate=profile,
                    timeout=timeout,
                    allow_redirects=True,
                )
                last_status = int(resp.status_code)
                if last_status in (403, 429, 503):
                    was_blocked = True
                    last_error = f"HTTP {last_status} anti-bot block ({profile})"
                    continue
                if last_status >= 400:
                    last_error = f"HTTP {last_status} error"
                    continue
                html = resp.text or ""
                if _is_captcha_or_block_html(html):
                    was_blocked = True
                    last_error = f"CAPTCHA / robot-check interstitial detected ({profile})"
                    continue
                return {
                    "ok": True,
                    "html": html,
                    "status_code": last_status,
                    "blocked": False,
                    "error": None,
                    "profile": profile,
                }
            except Exception as exc:
                last_error = str(exc)
                logger.debug("curl_cffi fetch failed (%s): %s", profile, exc)

    # Standard requests fallback
    try:
        headers = {**base_headers, "User-Agent": USER_AGENTS["chrome131"]}
        resp = std_requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        last_status = int(resp.status_code)
        if last_status in (403, 429, 503):
            return {
                "ok": False,
                "html": "",
                "status_code": last_status,
                "blocked": True,
                "error": f"HTTP {last_status} anti-bot block",
            }
        if last_status >= 400:
            return {
                "ok": False,
                "html": "",
                "status_code": last_status,
                "blocked": was_blocked,
                "error": f"HTTP {last_status} error",
            }
        html = resp.text or ""
        if _is_captcha_or_block_html(html):
            return {
                "ok": False,
                "html": "",
                "status_code": last_status,
                "blocked": True,
                "error": "CAPTCHA / robot-check interstitial detected",
            }
        return {
            "ok": True,
            "html": html,
            "status_code": last_status,
            "blocked": False,
            "error": None,
            "profile": "requests",
        }
    except Exception as exc:
        return {
            "ok": False,
            "html": "",
            "status_code": last_status,
            "blocked": was_blocked,
            "error": last_error or str(exc),
        }


def _extract_json_ld(soup: BeautifulSoup) -> Dict[str, Any]:
    """Tier 1: Extract Product/Offer schema from JSON-LD script blocks."""
    result: Dict[str, Any] = {}

    def _walk(node: Any) -> Optional[Dict[str, Any]]:
        if isinstance(node, list):
            for item in node:
                found = _walk(item)
                if found:
                    return found
            return None
        if not isinstance(node, dict):
            return None
        node_type = node.get("@type")
        is_product = (
            node_type == "Product"
            or (isinstance(node_type, list) and "Product" in node_type)
        )
        if is_product:
            return node
        if "@graph" in node:
            return _walk(node["@graph"])
        return None

    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text(strip=True)
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except Exception:
            continue
        product = _walk(payload)
        if not product:
            continue

        title = product.get("name")
        brand_obj = product.get("brand")
        brand = brand_obj.get("name") if isinstance(brand_obj, dict) else brand_obj
        image = product.get("image")
        if isinstance(image, list) and image:
            image = image[0]
        if isinstance(image, dict):
            image = image.get("url")

        offers = product.get("offers")
        offer_obj: Optional[Dict[str, Any]] = None
        if isinstance(offers, list) and offers:
            offer_obj = offers[0] if isinstance(offers[0], dict) else None
        elif isinstance(offers, dict):
            offer_obj = offers

        selling_price: Optional[float] = None
        mrp: Optional[float] = None
        currency: Optional[str] = None
        if offer_obj:
            selling_price = _clean_price_value(
                offer_obj.get("price") or offer_obj.get("lowPrice")
            )
            mrp = _clean_price_value(offer_obj.get("highPrice"))
            curr = offer_obj.get("priceCurrency")
            if curr == "USD":
                currency = "$"
            elif curr == "INR":
                currency = "₹"

        if title or selling_price:
            result = {
                "title": str(title).strip() if title else None,
                "brand": str(brand).strip() if brand else None,
                "image_url": str(image).strip() if image else None,
                "selling_price": selling_price,
                "mrp": mrp,
                "currency_symbol": currency,
            }
            if selling_price:
                return result
    return result


def _extract_flipkart_tier2(soup: BeautifulSoup, html: str) -> Dict[str, Any]:
    """Tier 2 (Flipkart): Brand + title, selling price, and MRP fallbacks."""
    brand = None
    for sel in ("span.mEh187", "span._2WkVRV", "div._2B099V a"):
        el = soup.select_one(sel)
        if el and el.get_text(strip=True):
            brand = el.get_text(" ", strip=True)
            break

    title = None
    for sel in ("span.VU-ZEz", "span.B_NuCI", "h1.v1zwn21n", "h1._6EBuvT", "h1"):
        el = soup.select_one(sel)
        if el and el.get_text(strip=True):
            raw_t = el.get_text(" ", strip=True)
            title = re.sub(r"\s*\.\.\.\s*more\s*$", "", raw_t, flags=re.IGNORECASE).strip()
            break
    if not title:
        og = soup.find("meta", attrs={"property": "og:title"})
        if og and og.get("content"):
            title = og["content"].strip()
    if not title and soup.title and soup.title.string:
        title = soup.title.string.split("Price in India")[0].strip(" -|")
    if brand and title and not title.lower().startswith(brand.lower()):
        title = f"{brand} {title}".strip()

    image_url = None
    for sel in ("img.DByuf4", "img._396cs4", "img._2r_T1I", "meta[property='og:image']"):
        el = soup.select_one(sel)
        if el:
            image_url = el.get("src") or el.get("content")
            if image_url:
                break

    selling_price: Optional[float] = None
    price_el = None
    for sel in (
        "div.Nx9bqj.CxhGGd",
        "div.Nx9bqj",
        "div._30jeq3._16Jk6d",
        "div._30jeq3",
        "div.v1zwn21n.v1zwn20",
        "div.hZ3P6w",
    ):
        el = soup.select_one(sel)
        if el:
            val = _clean_price_value(el.get_text(" ", strip=True))
            if val:
                selling_price = val
                price_el = el
                break

    # Embedded JSON fallback ("finalPrice", "sellingPrice", "mrp", "strikeOffPrice")
    if selling_price is None:
        for pat in (
            r'"finalPrice"\s*:\s*(\d+(?:\.\d+)?)',
            r'"sellingPrice"\s*:\s*(\d+(?:\.\d+)?)',
            r'"specialPrice"\s*:\s*(\d+(?:\.\d+)?)',
        ):
            m = re.search(pat, html)
            if m:
                selling_price = _clean_price_value(m.group(1))
                if selling_price:
                    break

    # MRP: CSS selectors
    mrp: Optional[float] = None
    for sel in (
        "div.yRaY8j.A6\\+E6v",
        "div.yRaY8j",
        "div._3I9_wc._2p6lqe",
        "div._3I9_wc",
        "div.kRYCnD",
    ):
        el = soup.select_one(sel)
        if el:
            val = _clean_price_value(el.get_text(" ", strip=True))
            if val and (selling_price is None or val >= selling_price):
                mrp = val
                break

    if mrp is None:
        for pat in (r'"mrp"\s*:\s*(\d+(?:\.\d+)?)', r'"strikeOffPrice"\s*:\s*(\d+(?:\.\d+)?)'):
            m = re.search(pat, html)
            if m:
                candidate = _clean_price_value(m.group(1))
                if candidate and (selling_price is None or candidate >= selling_price):
                    mrp = candidate
                    break

    # DOM sibling traversal around price_el
    if mrp is None and price_el is not None and price_el.parent is not None:
        for sib in price_el.parent.find_all(["div", "span", "s", "del"]):
            if sib is price_el:
                continue
            txt = sib.get_text(" ", strip=True)
            if "%" in txt:
                continue
            candidate = _clean_price_value(txt)
            if candidate and selling_price and candidate > selling_price:
                mrp = candidate
                break

    # % off badge math fallback: selling_price / (1 - pct/100)
    if mrp is None and selling_price is not None:
        pct_match = None
        for sel in ("div.UkUFwK.WW8yVX span", "div.UkUFwK span", "div._3Ay6Sb._31Dcoz span", "div._3Ay6Sb"):
            el = soup.select_one(sel)
            if el:
                m = re.search(r"(\d{1,2})\s*%\s*off", el.get_text(" ", strip=True), re.IGNORECASE)
                if m:
                    pct_match = int(m.group(1))
                    break
        if pct_match is None and price_el is not None and price_el.parent is not None:
            m = re.search(r"(\d{1,2})\s*%\s*off", price_el.parent.get_text(" ", strip=True), re.IGNORECASE)
            if m:
                pct_match = int(m.group(1))
        if pct_match and 0 < pct_match < 95:
            mrp = round(selling_price / (1.0 - (pct_match / 100.0)), 2)

    return {
        "title": title,
        "image_url": image_url,
        "selling_price": selling_price,
        "mrp": mrp,
    }


def _extract_amazon_tier2(soup: BeautifulSoup, html: str, url: str) -> Dict[str, Any]:
    """Tier 2 (Amazon.in / Amazon.com): Buy Box inputs, offscreen nodes, split whole/fraction, JSON."""
    title = None
    for sel in ("#productTitle", "#title span", "h1#title", "meta[property='og:title']"):
        el = soup.select_one(sel)
        if el:
            txt = el.get("content") if el.name == "meta" else el.get_text(" ", strip=True)
            if txt and txt.strip():
                title = txt.strip()
                break

    image_url = None
    for sel in ("#landingImage", "#imgBlkFront", "img[data-old-hires]", "meta[property='og:image']"):
        el = soup.select_one(sel)
        if el:
            image_url = el.get("data-old-hires") or el.get("src") or el.get("content")
            if image_url:
                break

    selling_price: Optional[float] = None
    price_text_hint = ""

    # 1) Hidden Buy Box inputs
    for sel in ("#twister-plus-price-data-price", "#attach-base-product-price", "input#priceValue"):
        el = soup.select_one(sel)
        if el and el.get("value"):
            val = _clean_price_value(el["value"])
            if val:
                selling_price = val
                break

    # 2) Iterate through all non-empty .a-price .a-offscreen nodes inside Buy Box first, then global
    if selling_price is None:
        search_scopes = []
        for scope_sel in ("#corePriceDisplay_desktop_feature_div", "#corePrice_feature_div", "#apex_desktop", "#ppd"):
            sc = soup.select_one(scope_sel)
            if sc is not None:
                search_scopes.append(sc)
        search_scopes.append(soup)

        for scope in search_scopes:
            for price_box in scope.select(".a-price"):
                # Skip strikethrough MRP nodes when looking for selling price
                classes = price_box.get("class") or []
                if "a-text-price" in classes or price_box.get("data-a-strike") == "true":
                    continue
                offscreen = price_box.select_one(".a-offscreen")
                if offscreen:
                    txt = offscreen.get_text(" ", strip=True)
                    if not txt:
                        continue
                    val = _clean_price_value(txt)
                    if val:
                        selling_price = val
                        price_text_hint = txt
                        break
            if selling_price is not None:
                break

    # 3) Split .a-price-whole + .a-price-fraction
    if selling_price is None:
        for price_box in soup.select(".a-price"):
            classes = price_box.get("class") or []
            if "a-text-price" in classes or price_box.get("data-a-strike") == "true":
                continue
            whole_el = price_box.select_one(".a-price-whole")
            if not whole_el:
                continue
            whole_txt = re.sub(r"[^\d]", "", whole_el.get_text(strip=True))
            if not whole_txt:
                continue
            frac_el = price_box.select_one(".a-price-fraction")
            frac_txt = re.sub(r"[^\d]", "", frac_el.get_text(strip=True)) if frac_el else "00"
            val = _clean_price_value(f"{whole_txt}.{frac_txt or '00'}")
            if val:
                selling_price = val
                price_text_hint = price_box.get_text(" ", strip=True)
                break

    # 4) Embedded "priceToPay" JSON
    if selling_price is None:
        m = re.search(
            r'"priceToPay"\s*:\s*\{[^}]*?"(?:amount|price)"\s*:\s*"?(\d+(?:\.\d+)?)"?',
            html,
        )
        if m:
            selling_price = _clean_price_value(m.group(1))

    # Extract strikethrough MRP
    mrp: Optional[float] = None
    for mrp_sel in (
        ".basisPrice span.a-price.a-text-price .a-offscreen",
        "span.a-price.a-text-price .a-offscreen",
        "span[data-a-strike='true'] .a-offscreen",
        ".priceBlockStrikePriceString",
    ):
        for el in soup.select(mrp_sel):
            txt = el.get_text(" ", strip=True)
            if not txt:
                continue
            val = _clean_price_value(txt)
            if val and (selling_price is None or val >= selling_price):
                mrp = val
                if not price_text_hint:
                    price_text_hint = txt
                break
        if mrp is not None:
            break

    if mrp is None:
        m = re.search(
            r'"basisPrice"\s*:\s*\{[^}]*?"(?:amount|price)"\s*:\s*"?(\d+(?:\.\d+)?)"?',
            html,
        )
        if m:
            candidate = _clean_price_value(m.group(1))
            if candidate and (selling_price is None or candidate >= selling_price):
                mrp = candidate

    # % off badge fallback on Amazon
    if mrp is None and selling_price is not None:
        pct_el = soup.select_one(".savingsPercentage, span.savingPriceOverride")
        if pct_el:
            m = re.search(r"(\d{1,2})\s*%", pct_el.get_text(" ", strip=True))
            if m:
                pct = int(m.group(1))
                if 0 < pct < 95:
                    mrp = round(selling_price / (1.0 - (pct / 100.0)), 2)

    currency = _detect_currency(url, price_text_hint)
    return {
        "title": title,
        "image_url": image_url,
        "selling_price": selling_price,
        "mrp": mrp,
        "currency_symbol": currency,
    }


def audit_product_url(raw_url: str) -> Dict[str, Any]:
    """Normalize URL, fetch HTML, and run 3-tier price & MRP extraction."""
    identity = parse_product_identity(raw_url)
    canonical_url = identity["canonical_url"]
    platform = identity["platform"]
    product_id = identity["product_id"]
    currency = identity["currency_symbol"]

    if not canonical_url or not canonical_url.startswith("http"):
        return {
            "ok": False,
            "blocked": False,
            "error": "Please enter a valid Amazon or Flipkart product URL.",
            "platform": platform,
            "product_id": product_id,
            "url": canonical_url,
        }

    fetch_res = fetch_page_html(canonical_url)
    if not fetch_res["ok"]:
        return {
            "ok": False,
            "blocked": bool(fetch_res.get("blocked")),
            "error": fetch_res.get("error") or "Failed to fetch product page.",
            "platform": platform,
            "product_id": product_id,
            "url": canonical_url,
            "currency_symbol": currency,
        }

    html = fetch_res["html"]
    soup = BeautifulSoup(html, "html.parser")

    # Tier 1: Schema.org JSON-LD
    tier1 = _extract_json_ld(soup)

    # Tier 2: Platform-specific selectors & fallbacks
    if platform == "Flipkart":
        tier2 = _extract_flipkart_tier2(soup, html)
    elif "Amazon" in platform:
        tier2 = _extract_amazon_tier2(soup, html, canonical_url)
    else:
        tier2 = _extract_amazon_tier2(soup, html, canonical_url)
        if not tier2.get("selling_price"):
            tier2 = _extract_flipkart_tier2(soup, html)

    title = tier2.get("title") or tier1.get("title") or f"{platform} Product ({product_id})"
    image_url = tier2.get("image_url") or tier1.get("image_url") or ""
    selling_price = tier2.get("selling_price") or tier1.get("selling_price")
    mrp = tier2.get("mrp") or tier1.get("mrp")
    currency = tier2.get("currency_symbol") or tier1.get("currency_symbol") or currency

    tier_used = "Tier 1 (Schema.org JSON-LD)" if (tier1.get("selling_price") and not tier2.get("selling_price")) else "Tier 2 (Platform DOM + Fallback)"
    if tier1.get("selling_price") and tier2.get("selling_price"):
        tier_used = "Tier 1 + Tier 2 Verified"

    if selling_price is None:
        return {
            "ok": False,
            "blocked": False,
            "error": "Could not extract a live selling price from the product page.",
            "platform": platform,
            "product_id": product_id,
            "url": canonical_url,
            "title": title,
            "image_url": image_url,
            "currency_symbol": currency,
        }

    if mrp is None or mrp < selling_price:
        mrp = selling_price

    return {
        "ok": True,
        "blocked": False,
        "error": None,
        "platform": platform,
        "product_id": product_id,
        "url": canonical_url,
        "title": title,
        "image_url": image_url,
        "currency_symbol": currency,
        "selling_price": round(float(selling_price), 2),
        "mrp": round(float(mrp), 2),
        "extraction_tier": tier_used,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
    }


def extract_search_keywords(title: str, max_tokens: int = 7) -> str:
    """Extract core brand + model keywords from a noisy product title."""
    cleaned = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", title or "")
    cleaned = re.sub(r"[^A-Za-z0-9.+/-]+", " ", cleaned)
    tokens: List[str] = []
    seen = set()
    for tok in cleaned.split():
        low = tok.lower().strip(".,-/")
        if not low or len(low) < 2 and not low.isdigit():
            continue
        if low in STOPWORDS:
            continue
        if low not in seen:
            seen.add(low)
            tokens.append(tok.strip(".,-/"))
        if len(tokens) >= max_tokens:
            break
    return " ".join(tokens) if tokens else (title or "").strip()[:60]


def _tokenize_for_similarity(text: str) -> List[str]:
    """Normalize text into meaningful comparison tokens."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", (text or "").lower())
    return [t for t in cleaned.split() if t and t not in STOPWORDS and (len(t) > 1 or t.isdigit())]


def compute_title_similarity(query_title: str, candidate_title: str) -> float:
    """Compute weighted token-overlap similarity in [0.0, 1.0]."""
    q_tokens = _tokenize_for_similarity(query_title)
    c_tokens = _tokenize_for_similarity(candidate_title)
    if not q_tokens or not c_tokens:
        return 0.0

    q_set = set(q_tokens[:10])  # Prioritize leading brand + model tokens
    c_set = set(c_tokens)
    overlap = q_set & c_set
    if not overlap:
        return 0.0

    # Recall over core query tokens + Jaccard blend, boosting alphanumeric model codes
    recall = len(overlap) / len(q_set)
    jaccard = len(overlap) / len(q_set | c_set)
    model_tokens = {t for t in q_set if any(ch.isdigit() for ch in t)}
    model_bonus = 0.0
    if model_tokens:
        model_bonus = 0.12 * (len(model_tokens & c_set) / len(model_tokens))

    score = (0.65 * recall) + (0.35 * jaccard) + model_bonus
    return round(min(1.0, score), 4)


def _parse_amazon_search_cards(html: str) -> List[Dict[str, Any]]:
    """Parse product cards from Amazon India search results."""
    soup = BeautifulSoup(html, "html.parser")
    cards: List[Dict[str, Any]] = []
    for node in soup.select('div[data-component-type="s-search-result"][data-asin]')[:12]:
        asin = (node.get("data-asin") or "").strip().upper()
        if not asin:
            continue
        title_el = node.select_one("h2 span") or node.select_one("h2 a span")
        title = title_el.get_text(" ", strip=True) if title_el else ""
        if not title:
            continue

        price: Optional[float] = None
        offscreen = node.select_one(".a-price:not(.a-text-price) .a-offscreen")
        if offscreen:
            price = _clean_price_value(offscreen.get_text(" ", strip=True))
        if price is None:
            whole = node.select_one(".a-price:not(.a-text-price) .a-price-whole")
            if whole:
                price = _clean_price_value(whole.get_text(" ", strip=True))
        if price is None:
            continue

        link_el = node.select_one("h2 a") or node.select_one("a.a-link-normal[href*='/dp/']")
        href = link_el.get("href") if link_el else f"/dp/{asin}"
        product_url = normalize_product_url(urljoin("https://www.amazon.in", href))
        cards.append(
            {
                "title": title,
                "price": price,
                "currency_symbol": "₹",
                "product_url": product_url,
            }
        )
    return cards


def _parse_flipkart_search_cards(html: str) -> List[Dict[str, Any]]:
    """Parse product cards from Flipkart search results."""
    soup = BeautifulSoup(html, "html.parser")
    cards: List[Dict[str, Any]] = []

    containers = soup.select("div[data-id]")[:15]
    if not containers:
        containers = soup.select("div._1AtVbE")[:15]

    for node in containers:
        link_el = (
            node.select_one("a.pIpigb")
            or node.select_one("a.CGtC98")
            or node.select_one("a.VJA3rP")
            or node.select_one("a.WKTcLC")
            or node.select_one("a[href*='/p/']")
        )
        if not link_el or not link_el.get("href"):
            continue

        title_el = (
            node.select_one("a.pIpigb")
            or node.select_one("div.KzDlHZ")
            or node.select_one("a.wjcEIp")
            or node.select_one("a.WKTcLC")
            or node.select_one("div._4rR01T")
            or link_el
        )
        title = title_el.get("title") or title_el.get_text(" ", strip=True)
        if not title or len(title) < 4:
            # Fallback to any titled anchor in the card
            for cand_a in node.select("a[href*='/p/']"):
                cand_t = cand_a.get("title") or cand_a.get_text(" ", strip=True)
                if cand_t and len(cand_t) >= 4 and "₹" not in cand_t:
                    title = cand_t
                    break
        if not title or len(title) < 4:
            continue

        price_el = (
            node.select_one("div.hZ3P6w")
            or node.select_one("div.Nx9bqj")
            or node.select_one("div._30jeq3")
        )
        price = _clean_price_value(price_el.get_text(" ", strip=True)) if price_el else None
        if price is None:
            continue

        product_url = normalize_product_url(urljoin("https://www.flipkart.com", link_el["href"]))
        cards.append(
            {
                "title": title.strip(),
                "price": price,
                "currency_symbol": "₹",
                "product_url": product_url,
            }
        )
    return cards


def find_cross_platform_match(
    title: str,
    source_platform: str,
    min_similarity: float = 0.35,
) -> Dict[str, Any]:
    """Query the competing Indian marketplace (Flipkart <-> Amazon.in) and match top cards.

    Always returns a guaranteed valid `search_url` (never '#').
    """
    keywords = extract_search_keywords(title)
    encoded_q = quote_plus(keywords)

    if source_platform == "Flipkart":
        competitor_platform = "Amazon India"
        search_url = f"https://www.amazon.in/s?k={encoded_q}"
    else:
        competitor_platform = "Flipkart"
        search_url = f"https://www.flipkart.com/search?q={encoded_q}"

    fetch_res = fetch_page_html(search_url, timeout=15)
    if not fetch_res["ok"]:
        return {
            "found": False,
            "competitor_platform": competitor_platform,
            "title": None,
            "price": None,
            "currency_symbol": "₹",
            "confidence_pct": 0.0,
            "product_url": None,
            "search_url": search_url,
            "keywords": keywords,
            "error": fetch_res.get("error") or "Competitor search blocked or unreachable.",
        }

    html = fetch_res["html"]
    if competitor_platform == "Amazon India":
        cards = _parse_amazon_search_cards(html)
    else:
        cards = _parse_flipkart_search_cards(html)

    best_card: Optional[Dict[str, Any]] = None
    best_score = 0.0
    for card in cards:
        score = compute_title_similarity(title, card["title"])
        if score >= min_similarity and score > best_score:
            best_score = score
            best_card = card

    if not best_card:
        return {
            "found": False,
            "competitor_platform": competitor_platform,
            "title": None,
            "price": None,
            "currency_symbol": "₹",
            "confidence_pct": 0.0,
            "product_url": None,
            "search_url": search_url,
            "keywords": keywords,
            "error": "No competitor listing met the 35% match confidence threshold.",
        }

    return {
        "found": True,
        "competitor_platform": competitor_platform,
        "title": best_card["title"],
        "price": best_card["price"],
        "currency_symbol": best_card.get("currency_symbol", "₹"),
        "confidence_pct": round(best_score * 100.0, 1),
        "product_url": best_card["product_url"] or search_url,
        "search_url": search_url,
        "keywords": keywords,
        "error": None,
    }
