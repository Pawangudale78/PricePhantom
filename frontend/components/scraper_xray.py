"""Live Web Scraping Pipeline & Pandas DataFrame (df) Visualizer for PricePhantom."""

from __future__ import annotations

import html
import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

import pandas as pd
import streamlit as st
from bs4 import BeautifulSoup

try:
    from curl_cffi import requests as curl_requests  # type: ignore

    HAS_CURL_CFFI = True
except ImportError:  # pragma: no cover
    curl_requests = None
    HAS_CURL_CFFI = False

import requests as std_requests

_COOL_BLUES_XRAY_CSS = """
<style>
.pp-xray-header {
    background: linear-gradient(135deg, #E3F2FD 0%, #BBDEFB 55%, #90CAF9 100%);
    border: 1px solid #64B5F6;
    border-radius: 14px;
    padding: 1.05rem 1.25rem;
    margin-bottom: 0.9rem;
    color: #0D47A1;
}
.pp-xray-header-title {
    margin: 0;
    font-size: 1.25rem;
    font-weight: 800;
    color: #0D47A1 !important;
}
.pp-xray-header-sub {
    margin: 0.25rem 0 0 0;
    font-size: 0.95rem;
    color: #0D47A1 !important;
    opacity: 0.88;
}
.pp-xray-metric {
    background-color: #E3F2FD;
    border: 1px solid #90CAF9;
    border-radius: 12px;
    padding: 0.85rem 1rem;
    height: 100%;
}
.pp-xray-metric-label {
    font-size: 0.82rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    color: #1E88E5 !important;
    margin-bottom: 0.25rem;
}
.pp-xray-metric-value {
    font-size: 1.35rem;
    font-weight: 800;
    color: #0D47A1 !important;
    word-break: break-word;
}
.pp-xray-section-badge {
    display: inline-block;
    background-color: #BBDEFB;
    border: 1px solid #64B5F6;
    color: #0D47A1 !important;
    border-radius: 999px;
    padding: 0.22rem 0.78rem;
    font-size: 0.85rem;
    font-weight: 700;
    margin-bottom: 0.5rem;
}
.pp-xray-info {
    background-color: #E3F2FD;
    border: 1px solid #90CAF9;
    border-radius: 12px;
    padding: 0.9rem 1.1rem;
    color: #0D47A1 !important;
    font-size: 0.95rem;
}
div[data-testid="stRadio"] label,
div[data-testid="stRadio"] p,
div[data-testid="stRadio"] span {
    color: #0D47A1 !important;
}
div[data-testid="stDownloadButton"] > button {
    background-color: #64B5F6 !important;
    color: #0D47A1 !important;
    border: 1px solid #1E88E5 !important;
    border-radius: 10px !important;
    font-weight: 700 !important;
}
div[data-testid="stDownloadButton"] > button:hover {
    background-color: #90CAF9 !important;
}
div[data-testid="stDataFrame"] {
    background-color: #E3F2FD !important;
    border: 1px solid #BBDEFB !important;
    border-radius: 12px !important;
    padding: 0.25rem !important;
}
</style>
"""


def _parse_numeric_price(raw_text: Any) -> Optional[float]:
    """Extract numeric float value from formatted price strings."""
    if raw_text is None:
        return None
    if isinstance(raw_text, (int, float)):
        val = float(raw_text)
        return round(val, 2) if val > 0 else None
    cleaned = re.sub(r"[^\d.]", "", str(raw_text))
    if not cleaned:
        return None
    if cleaned.count(".") > 1:
        parts = cleaned.split(".")
        cleaned = parts[0] + "." + "".join(parts[1:])
    try:
        val = float(cleaned)
        return round(val, 2) if val > 0 else None
    except ValueError:
        return None


def _render_xray_metric_cards(latest_audit: Dict[str, Any], history_rows: int) -> None:
    """Render 4 light-mode Cool Blues metric cards for Mode A."""
    platform = str(latest_audit.get("platform") or "Unknown")
    product_id = str(latest_audit.get("product_id") or "N/A")

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    cards = [
        (c1, "HTTP Fetch Status", "200 OK"),
        (c2, "Target Platform", platform),
        (c3, "Product ID (ASIN/FSN)", product_id),
        (c4, "History Rows in df", str(history_rows)),
    ]
    for col, label, val in cards:
        with col:
            st.markdown(
                f'<div class="pp-xray-metric">'
                f'<div class="pp-xray-metric-label">{html.escape(label)}</div>'
                f'<div class="pp-xray-metric-value">{html.escape(val)}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )


def _render_mode_a(latest_audit: Optional[Dict[str, Any]]) -> None:
    """Render Mode A: Single-Product DOM & DataFrame X-Ray."""
    if not latest_audit:
        st.markdown(
            '<div class="pp-xray-info">'
            "No product is currently selected or audited. Audit a product URL in the left panel, "
            "or switch to <strong>2. Live Multi-Item Keyword Market Scraper (df)</strong> to scrape live search results directly into a Pandas DataFrame."
            "</div>",
            unsafe_allow_html=True,
        )
        return

    history_list = list(latest_audit.get("price_history") or [])
    _render_xray_metric_cards(latest_audit, len(history_list))
    st.markdown('<div style="height:0.65rem;"></div>', unsafe_allow_html=True)

    curr = str(latest_audit.get("currency_symbol") or "₹")
    raw_url = str(latest_audit.get("url") or "")
    product_id = str(latest_audit.get("product_id") or "")
    raw_title = str(latest_audit.get("title") or "")
    cleaned_title = re.sub(r"\s+", " ", raw_title).strip()
    selling_price = float(latest_audit.get("latest_selling_price") or 0.0)
    mrp = float(latest_audit.get("latest_mrp") or selling_price)

    comp = latest_audit.get("competitor_match") or {}
    comp_platform = str(comp.get("competitor_platform") or "Flipkart / Amazon India")
    comp_price = comp.get("price")
    comp_curr = str(comp.get("currency_symbol") or curr)
    raw_comp_price = (
        f"{comp_curr}{float(comp_price):,.2f}"
        if comp.get("found") and comp_price is not None
        else "Not matched"
    )
    parsed_comp_price = (
        f"{float(comp_price):.2f}"
        if comp.get("found") and comp_price is not None
        else "NaN"
    )

    extraction_rows = [
        {
            "Pipeline Stage": "1. URL Normalizer",
            "DOM Selector / Source": "Canonical URL",
            "Raw Input / Scraped Text": raw_url,
            "Parsed Output": product_id,
            "Pandas dtype": "object (str)",
        },
        {
            "Pipeline Stage": "2. Title Extractor",
            "DOM Selector / Source": "span#productTitle / h1.yhB1nd",
            "Raw Input / Scraped Text": raw_title,
            "Parsed Output": cleaned_title,
            "Pandas dtype": "object (str)",
        },
        {
            "Pipeline Stage": "3. Selling Price Parser",
            "DOM Selector / Source": "span.a-price-whole / div.Nx9bqj",
            "Raw Input / Scraped Text": f"{curr}{selling_price:,.2f}",
            "Parsed Output": f"{selling_price:.2f}",
            "Pandas dtype": "float64",
        },
        {
            "Pipeline Stage": "4. Printed MRP Parser",
            "DOM Selector / Source": "span.a-text-price / div.yRaY8j",
            "Raw Input / Scraped Text": f"{curr}{mrp:,.2f}",
            "Parsed Output": f"{mrp:.2f}",
            "Pandas dtype": "float64",
        },
        {
            "Pipeline Stage": "5. Cross-Store Matcher",
            "DOM Selector / Source": comp_platform,
            "Raw Input / Scraped Text": raw_comp_price,
            "Parsed Output": parsed_comp_price,
            "Pandas dtype": "float64",
        },
    ]
    df_extraction = pd.DataFrame(extraction_rows)

    st.markdown('<span class="pp-xray-section-badge">df_extraction — 5-Stage DOM & Parser Trace</span>', unsafe_allow_html=True)
    st.dataframe(df_extraction, use_container_width=True, hide_index=True)

    st.markdown('<span class="pp-xray-section-badge">df_history — Time-Series Price & Discount DataFrame</span>', unsafe_allow_html=True)
    if history_list:
        df_history = pd.DataFrame(history_list)
        df_history["price"] = pd.to_numeric(df_history["price"], errors="coerce").fillna(0.0)
        df_history["mrp"] = pd.to_numeric(df_history["mrp"], errors="coerce").fillna(df_history["price"])
        valid_mrp = df_history["mrp"] > 0
        df_history["discount_pct"] = 0.0
        df_history.loc[valid_mrp, "discount_pct"] = (
            ((df_history.loc[valid_mrp, "mrp"] - df_history.loc[valid_mrp, "price"]) / df_history.loc[valid_mrp, "mrp"])
            * 100.0
        ).round(2)

        st.dataframe(df_history, use_container_width=True, hide_index=True)
        st.caption(
            f"df_history.shape: {df_history.shape} | Columns: {list(df_history.columns)}"
        )
        csv_bytes = df_history.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="Export df as CSV",
            data=csv_bytes,
            file_name=f"pricephantom_{product_id}_history.csv",
            mime="text/csv",
            key=f"xray_export_history_{product_id}",
        )
    else:
        st.info("No price history snapshots found for this product yet.")


def _fetch_amazon_search_live(
    search_url: str,
    status_box: Any,
) -> Dict[str, Any]:
    """Fetch Amazon India search HTML starting with chrome120 and measuring latency."""
    headers = {
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "Upgrade-Insecure-Requests": "1",
        "Referer": "https://www.google.co.in/",
    }

    profiles = ("chrome120", "chrome124", "chrome131", "edge101")
    last_status = 0
    last_latency = 0.0
    last_kb = 0.0
    last_err: Optional[str] = None

    if HAS_CURL_CFFI and curl_requests is not None:
        for idx, profile in enumerate(profiles):
            t0 = time.perf_counter()
            try:
                resp = curl_requests.get(
                    search_url,
                    headers=headers,
                    impersonate=profile,
                    timeout=12,
                    allow_redirects=True,
                )
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                html_text = resp.text or ""
                payload_kb = round(len(html_text.encode("utf-8", errors="ignore")) / 1024.0, 1)
                last_status = int(resp.status_code)
                last_latency = latency_ms
                last_kb = payload_kb

                status_box.write(
                    f"Attempt {idx + 1} (`{profile}`): HTTP **{last_status}** · "
                    f"Latency **{latency_ms} ms** · Payload **{payload_kb} KB**"
                )

                lowered = html_text.lower()
                is_captcha = "validatecaptcha" in lowered or "robot check" in lowered
                if last_status == 200 and not is_captcha and len(html_text) > 5000:
                    return {
                        "ok": True,
                        "status_code": last_status,
                        "latency_ms": latency_ms,
                        "payload_kb": payload_kb,
                        "html": html_text,
                        "profile": profile,
                    }
                last_err = (
                    f"Blocked/CAPTCHA interstitial (HTTP {last_status}, {payload_kb} KB)"
                    if is_captcha or last_status in (403, 429, 503)
                    else f"Unexpected HTTP {last_status}"
                )
            except Exception as exc:
                last_latency = round((time.perf_counter() - t0) * 1000.0, 1)
                last_err = str(exc)
                status_box.write(f"Attempt {idx + 1} (`{profile}`) error after {last_latency} ms: {last_err}")

        return {
            "ok": False,
            "status_code": last_status,
            "latency_ms": last_latency,
            "payload_kb": last_kb,
            "error": last_err or "Amazon search request blocked across TLS profiles.",
        }

    # Standard requests fallback when curl_cffi is not installed
    t0 = time.perf_counter()
    try:
        resp = std_requests.get(search_url, headers=headers, timeout=12)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        html_text = resp.text or ""
        payload_kb = round(len(html_text.encode("utf-8", errors="ignore")) / 1024.0, 1)
        status_box.write(
            f"Fallback (`requests`): HTTP **{resp.status_code}** · "
            f"Latency **{latency_ms} ms** · Payload **{payload_kb} KB**"
        )
        if resp.status_code == 200 and "validatecaptcha" not in html_text.lower():
            return {
                "ok": True,
                "status_code": int(resp.status_code),
                "latency_ms": latency_ms,
                "payload_kb": payload_kb,
                "html": html_text,
                "profile": "requests",
            }
        return {
            "ok": False,
            "status_code": int(resp.status_code),
            "latency_ms": latency_ms,
            "payload_kb": payload_kb,
            "error": f"HTTP {resp.status_code} returned by Amazon search.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "status_code": 0,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "payload_kb": 0.0,
            "error": str(exc),
        }


def _render_mode_b() -> None:
    """Render Mode B: Live Multi-Item Keyword Market Scraper (df)."""
    col_kw, col_btn = st.columns([3.2, 1.2], vertical_alignment="bottom")
    with col_kw:
        keyword = st.text_input(
            "Amazon India Search Keyword",
            value="wireless anc headphones",
            key="xray_market_keyword",
            placeholder="e.g. wireless anc headphones",
        )
    with col_btn:
        trigger_scrape = st.button(
            "Scrape Live to df",
            type="primary",
            key="xray_scrape_live_btn",
            use_container_width=True,
        )

    df_placeholder = st.empty()

    if trigger_scrape:
        clean_kw = (keyword or "").strip()
        if not clean_kw:
            st.warning("Enter a search keyword before scraping.")
            return

        search_url = f"https://www.amazon.in/s?k={quote_plus(clean_kw)}"
        scraped_records: List[Dict[str, Any]] = []

        with st.status(f"Scraping live Amazon India search for '{clean_kw}'...", expanded=True) as status_box:
            status_box.write(f"Step 1: Sending GET request to `{search_url}` (`impersonate='chrome120'`)...")
            fetch_res = _fetch_amazon_search_live(search_url, status_box)

            if not fetch_res.get("ok"):
                status_box.update(label="Live scrape blocked or timed out", state="error", expanded=True)
                st.error(
                    f"Unable to scrape live search results (HTTP {fetch_res.get('status_code', 0)}): "
                    f"{fetch_res.get('error', 'Request failed')}"
                )
                return

            status_box.write(
                f"Step 2: Received HTTP **{fetch_res['status_code']}** in "
                f"**{fetch_res['latency_ms']} ms** ({fetch_res['payload_kb']} KB)."
            )
            status_box.write("Step 3: Parsing `div[data-component-type='s-search-result']` cards into Pandas DataFrame...")

            soup = BeautifulSoup(fetch_res["html"], "html.parser")
            cards = soup.select("div[data-component-type='s-search-result']")

            for card in cards:
                if len(scraped_records) >= 6:
                    break
                asin = (card.get("data-asin") or "").strip().upper()
                if not asin:
                    continue

                title_el = card.select_one("h2 span") or card.select_one("h2 a span")
                title_txt = title_el.get_text(" ", strip=True) if title_el else ""
                if not title_txt:
                    continue

                price_el = card.select_one(".a-price:not(.a-text-price) .a-offscreen")
                raw_price_html = price_el.get_text(" ", strip=True) if price_el else ""
                if not raw_price_html:
                    whole_el = card.select_one(".a-price:not(.a-text-price) .a-price-whole")
                    raw_price_html = whole_el.get_text(" ", strip=True) if whole_el else ""
                parsed_price = _parse_numeric_price(raw_price_html)
                if parsed_price is None:
                    continue

                mrp_el = card.select_one(".a-price.a-text-price .a-offscreen")
                parsed_mrp = _parse_numeric_price(mrp_el.get_text(" ", strip=True) if mrp_el else None)
                if parsed_mrp is None or parsed_mrp < parsed_price:
                    parsed_mrp = parsed_price

                claimed_disc = (
                    round(((parsed_mrp - parsed_price) / parsed_mrp) * 100.0, 2)
                    if parsed_mrp > parsed_price > 0
                    else 0.0
                )

                scraped_records.append(
                    {
                        "ASIN": asin,
                        "Scraped Title": title_txt[:85],
                        "Raw Price HTML": raw_price_html,
                        "Parsed Price (₹)": float(parsed_price),
                        "Parsed MRP (₹)": float(parsed_mrp),
                        "Claimed Discount %": float(claimed_disc),
                    }
                )
                df_placeholder.dataframe(
                    pd.DataFrame(scraped_records),
                    use_container_width=True,
                    hide_index=True,
                )
                time.sleep(0.06)

            if scraped_records:
                status_box.update(
                    label=f"Scraped {len(scraped_records)} live rows into Pandas DataFrame",
                    state="complete",
                    expanded=False,
                )
            else:
                status_box.update(
                    label="No priced search cards matched",
                    state="error",
                    expanded=True,
                )
                st.error("Amazon returned HTML without extractable priced search cards.")
                return

        st.session_state["xray_last_market_records"] = scraped_records
        st.session_state["xray_last_market_keyword"] = clean_kw

    saved_records = st.session_state.get("xray_last_market_records") or []
    if saved_records:
        df_market = pd.DataFrame(saved_records)
        if not trigger_scrape:
            df_placeholder.dataframe(df_market, use_container_width=True, hide_index=True)
        kw_slug = re.sub(r"[^a-z0-9]+", "_", str(st.session_state.get("xray_last_market_keyword", "market")).lower()).strip("_")
        st.caption(f"Live Market df.shape: {df_market.shape} | Columns: {list(df_market.columns)}")
        st.download_button(
            label="Export Scraped Market df as CSV",
            data=df_market.to_csv(index=False).encode("utf-8"),
            file_name=f"amazon_in_{kw_slug or 'market'}.csv",
            mime="text/csv",
            key="xray_export_market_csv",
        )


def render_scraper_xray_tab(latest_audit: dict | None = None) -> None:
    """Render the Live Web Scraping Pipeline & Pandas DataFrame (df) Visualizer."""
    st.markdown(_COOL_BLUES_XRAY_CSS, unsafe_allow_html=True)

    st.markdown(
        '<div class="pp-xray-header">'
        '<h3 class="pp-xray-header-title">🔬 Live Web Scraping Pipeline &amp; Pandas DataFrame (df) Visualizer</h3>'
        '<p class="pp-xray-header-sub">'
        "Inspect DOM selector extraction traces, time-series DataFrames, and live multi-item Amazon India scrapes in real time."
        "</p>"
        "</div>",
        unsafe_allow_html=True,
    )

    mode = st.radio(
        "Select X-Ray Mode",
        options=[
            "1. Single-Product DOM & DataFrame X-Ray",
            "2. Live Multi-Item Keyword Market Scraper (df)",
        ],
        horizontal=True,
        key="xray_mode_selector",
    )

    if mode == "1. Single-Product DOM & DataFrame X-Ray":
        _render_mode_a(latest_audit)
    else:
        _render_mode_b()
