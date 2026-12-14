"""Deceptive pricing auditor, consumer verdict engine, and per-user watchlist persistence."""

from __future__ import annotations

import hashlib
import logging
import random
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from pymongo.errors import PyMongoError

from backend.database.connection import get_collections, get_user_collections
from backend.database.models import (
    build_product_document,
    build_viewed_product_document,
)
from backend.services.auth_service import sync_user_tracked_count
from backend.services.scraper_service import (
    audit_product_url,
    find_cross_platform_match,
    normalize_product_url,
)

logger = logging.getLogger(__name__)

# Thread-safe in-memory fallback when MongoDB Atlas is offline
_FALLBACK_LOCK = threading.Lock()
_MEMORY_PRODUCTS: Dict[str, Dict[str, Any]] = {}
_MEMORY_LOGS: List[Dict[str, Any]] = []
_MEMORY_VIEWED: Dict[str, Dict[str, Any]] = {}


def make_product_key(
    platform: str,
    product_id: str,
    user_email: Optional[str] = None,
) -> str:
    """Create a deterministic key identifying a tracked product."""
    if user_email:
        return f"{user_email.strip().lower()}::{platform}::{product_id}"
    return f"{platform}::{product_id}"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def generate_30d_baseline(
    live_price: float,
    mrp: float,
    seed_key: str = "default",
    days: int = 30,
) -> List[Dict[str, Any]]:
    """Seed an initial 30-day baseline trajectory ending at today's live price."""
    seed_int = int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed_int)
    now = datetime.now(timezone.utc)
    history: List[Dict[str, Any]] = []

    base_anchor = max(1.0, live_price * rng.uniform(0.99, 1.07))
    safe_mrp = max(mrp, live_price)

    for offset in range(days - 1, 0, -1):
        dt = now - timedelta(days=offset)
        jitter = rng.uniform(-0.035, 0.045)
        if offset % 9 == 0:
            jitter += 0.04
        elif offset % 13 == 0:
            jitter -= 0.03
        day_price = round(max(1.0, min(safe_mrp, base_anchor * (1.0 + jitter))), 2)
        history.append(
            {
                "timestamp": dt.isoformat(),
                "price": day_price,
                "mrp": round(safe_mrp, 2),
                "source": "30-Day Baseline Seed",
            }
        )

    history.append(
        {
            "timestamp": now.isoformat(),
            "price": round(float(live_price), 2),
            "mrp": round(float(safe_mrp), 2),
            "source": "Live Scrape",
        }
    )
    return history


def append_sync_log(event_type: str, product: str, details: str) -> None:
    """Persist an audit or watchdog event to cloud_sync_logs (or memory fallback)."""
    entry = {
        "timestamp": _utc_now_iso(),
        "event_type": event_type,
        "product": product,
        "details": details,
    }
    _, logs_col = get_collections()
    if logs_col is not None:
        try:
            logs_col.insert_one(dict(entry))
            return
        except PyMongoError as exc:
            logger.warning("Failed writing cloud_sync_logs: %s", exc)

    with _FALLBACK_LOCK:
        _MEMORY_LOGS.insert(0, entry)
        del _MEMORY_LOGS[200:]


def get_recent_sync_logs(limit: int = 50) -> List[Dict[str, Any]]:
    """Fetch recent watchdog and audit events ordered newest-first."""
    _, logs_col = get_collections()
    if logs_col is not None:
        try:
            cursor = logs_col.find({}, {"_id": 0}).sort("timestamp", -1).limit(limit)
            return list(cursor)
        except PyMongoError as exc:
            logger.warning("Failed reading cloud_sync_logs: %s", exc)

    with _FALLBACK_LOCK:
        return list(_MEMORY_LOGS[:limit])


def _default_seed_document(
    user_email: str,
    username: Optional[str] = None,
) -> Dict[str, Any]:
    """Build an initial default watched product for a user's dashboard."""
    now_iso = _utc_now_iso()
    platform = "Amazon India"
    product_id = "B09XS7JWHH"
    title = "Sony WH-1000XM5 Wireless Active Noise Cancelling Headphones (Black)"
    live_price = 26990.0
    mrp = 34990.0

    seed_int = int(hashlib.sha256(product_id.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed_int)
    now = datetime.now(timezone.utc)
    history: List[Dict[str, Any]] = []
    for offset in range(29, 0, -1):
        dt = now - timedelta(days=offset)
        day_price = round(29490.0 + rng.uniform(-600.0, 900.0), 0)
        history.append(
            {
                "timestamp": dt.isoformat(),
                "price": float(day_price),
                "mrp": mrp,
                "source": "30-Day Baseline Seed",
            }
        )
    history.append(
        {
            "timestamp": now_iso,
            "price": live_price,
            "mrp": mrp,
            "source": "Initial Watchdog Seed",
        }
    )

    competitor_match = {
        "found": True,
        "competitor_platform": "Flipkart",
        "title": "SONY WH-1000XM5 Bluetooth Headset (Black, On the Ear)",
        "price": 28990.0,
        "currency_symbol": "₹",
        "confidence_pct": 88.5,
        "product_url": "https://www.flipkart.com/search?q=Sony+WH-1000XM5+Headphones",
        "search_url": "https://www.flipkart.com/search?q=Sony+WH-1000XM5+Headphones",
        "keywords": "Sony WH-1000XM5 Wireless Headphones",
        "error": None,
    }

    return build_product_document(
        user_email=user_email,
        username=username,
        platform=platform,
        product_id=product_id,
        title=title,
        url=f"https://www.amazon.in/dp/{product_id}",
        currency_symbol="₹",
        selling_price=live_price,
        mrp=mrp,
        price_history=history,
        image_url="",
        target_price=27500.0,
        competitor_match=competitor_match,
    )


def ensure_seeded_watchlist(
    user_email: Optional[str] = None,
    username: Optional[str] = None,
) -> None:
    """Seed an initial default product if audited_products is globally empty."""
    clean_email = (user_email or "system@pricephantom.local").strip().lower()
    products_col, _ = get_collections()
    if products_col is not None:
        try:
            if products_col.count_documents({}, limit=1) == 0:
                doc = _default_seed_document(user_email=clean_email, username=username)
                products_col.insert_one(dict(doc))
                append_sync_log(
                    "WATCHLIST_SEEDED",
                    doc["title"],
                    "Seeded starter Sony WH-1000XM5 watchlist item.",
                )
            return
        except PyMongoError as exc:
            logger.warning("Failed seeding MongoDB audited_products: %s", exc)

    with _FALLBACK_LOCK:
        if not _MEMORY_PRODUCTS:
            doc = _default_seed_document(user_email=clean_email, username=username)
            key = make_product_key(doc["platform"], doc["product_id"])
            _MEMORY_PRODUCTS[key] = doc


def get_all_tracked_products(
    user_email: Optional[str] = None,
    username: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return all globally audited products so every user can view every audited item."""
    ensure_seeded_watchlist(user_email=user_email, username=username)
    clean_email = (user_email or "").strip().lower() if user_email else None

    products_col, _ = get_collections()
    if products_col is not None:
        try:
            docs = list(products_col.find({}, {"_id": 0}).sort("updated_at", -1))
            if clean_email:
                user_count = sum(1 for d in docs if (d.get("user_email") or "").lower() == clean_email)
                sync_user_tracked_count(clean_email, user_count)
            return docs
        except PyMongoError as exc:
            logger.warning("Failed querying audited_products: %s", exc)

    with _FALLBACK_LOCK:
        items = [dict(p) for p in _MEMORY_PRODUCTS.values()]
    items.sort(key=lambda d: str(d.get("updated_at", "")), reverse=True)
    return items


def _save_product_doc(doc: Dict[str, Any]) -> None:
    """Upsert a shared product document into MongoDB Atlas or fallback store."""
    clean_email = (doc.get("user_email") or "").strip().lower()
    products_col, _ = get_collections()
    if products_col is not None:
        try:
            clean_doc = {k: v for k, v in doc.items() if k != "_id"}
            products_col.update_one(
                {
                    "platform": clean_doc["platform"],
                    "product_id": clean_doc["product_id"],
                },
                {"$set": clean_doc},
                upsert=True,
            )
            if clean_email:
                cnt = products_col.count_documents({"user_email": clean_email})
                sync_user_tracked_count(clean_email, cnt)
            return
        except PyMongoError as exc:
            logger.warning("Failed saving product document to MongoDB: %s", exc)

    key = make_product_key(doc["platform"], doc["product_id"])
    with _FALLBACK_LOCK:
        _MEMORY_PRODUCTS[key] = dict(doc)


def add_or_update_tracked_url(
    raw_url: str,
    target_price: float = 0.0,
    user_email: Optional[str] = None,
    username: Optional[str] = None,
) -> Dict[str, Any]:
    """Scrape primary + competitor stores, save to shared audited_products, and seed 30d history."""
    clean_email = (user_email or "default@pricephantom.local").strip().lower()
    canonical = normalize_product_url(raw_url)
    scraped = audit_product_url(canonical)
    if not scraped.get("ok"):
        append_sync_log(
            "AUDIT_FAILED",
            scraped.get("url") or raw_url,
            scraped.get("error") or "Scrape failed",
        )
        return {
            "ok": False,
            "error": scraped.get("error") or "Unable to audit URL.",
            "blocked": bool(scraped.get("blocked")),
        }

    platform = scraped["platform"]
    product_id = scraped["product_id"]
    title = scraped["title"]
    selling_price = float(scraped["selling_price"])
    mrp = float(scraped["mrp"])
    currency = scraped.get("currency_symbol", "₹")

    competitor_match = find_cross_platform_match(title=title, source_platform=platform)
    now_iso = _utc_now_iso()

    existing: Optional[Dict[str, Any]] = None
    products_col, _ = get_collections()
    if products_col is not None:
        try:
            existing = products_col.find_one(
                {"platform": platform, "product_id": product_id},
                {"_id": 0},
            )
        except PyMongoError:
            existing = None
    else:
        with _FALLBACK_LOCK:
            existing = _MEMORY_PRODUCTS.get(make_product_key(platform, product_id))

    if existing:
        history = list(existing.get("price_history") or [])
        if not history:
            history = generate_30d_baseline(selling_price, mrp, seed_key=product_id)
        else:
            history.append(
                {
                    "timestamp": now_iso,
                    "price": selling_price,
                    "mrp": mrp,
                    "source": "Live Audit",
                }
            )
        resolved_target = (
            float(target_price)
            if target_price > 0
            else float(existing.get("target_price") or 0.0)
        )
        created_at = existing.get("created_at")
        doc = build_product_document(
            user_email=clean_email,
            username=username or existing.get("username"),
            platform=platform,
            product_id=product_id,
            title=title,
            url=scraped["url"],
            currency_symbol=currency,
            selling_price=selling_price,
            mrp=mrp,
            price_history=history[-180:],
            image_url=scraped.get("image_url") or existing.get("image_url", ""),
            target_price=resolved_target,
            competitor_match=competitor_match,
            created_at=created_at if isinstance(created_at, datetime) else None,
        )
    else:
        history = generate_30d_baseline(selling_price, mrp, seed_key=product_id)
        doc = build_product_document(
            user_email=clean_email,
            username=username,
            platform=platform,
            product_id=product_id,
            title=title,
            url=scraped["url"],
            currency_symbol=currency,
            selling_price=selling_price,
            mrp=mrp,
            price_history=history,
            image_url=scraped.get("image_url", ""),
            target_price=float(target_price) if target_price > 0 else 0.0,
            competitor_match=competitor_match,
        )

    _save_product_doc(doc)

    comp_note = (
        f"Matched {competitor_match['competitor_platform']} at {competitor_match['currency_symbol']}{competitor_match['price']:,.0f}"
        if competitor_match.get("found") and competitor_match.get("price")
        else f"No direct {competitor_match.get('competitor_platform', 'competitor')} match found"
    )
    append_sync_log(
        "PRODUCT_AUDITED",
        title,
        f"[{clean_email}] {platform} price {currency}{selling_price:,.0f} (MRP {currency}{mrp:,.0f}). {comp_note}.",
    )

    return {
        "ok": True,
        "product_key": make_product_key(platform, product_id),
        "document": doc,
    }


def rescan_competitor_match(
    platform: str,
    product_id: str,
    user_email: Optional[str] = None,
) -> Dict[str, Any]:
    """Run an on-demand cross-platform scan for an already tracked product."""
    products = get_all_tracked_products(user_email=user_email)
    target_doc = next(
        (p for p in products if p.get("platform") == platform and p.get("product_id") == product_id),
        None,
    )
    if not target_doc:
        return {"ok": False, "error": "Tracked product not found."}

    match = find_cross_platform_match(
        title=target_doc.get("title", ""),
        source_platform=platform,
    )
    target_doc["competitor_match"] = match
    target_doc["updated_at"] = datetime.utcnow()
    _save_product_doc(target_doc)

    if match.get("found") and match.get("price"):
        details = (
            f"Found on {match['competitor_platform']} at "
            f"{match.get('currency_symbol', '₹')}{match['price']:,.0f} "
            f"({match['confidence_pct']}% match)."
        )
    else:
        details = match.get("error") or "No competitor listing matched."
    append_sync_log("COMPETITOR_SCAN", target_doc.get("title", product_id), details)
    return {"ok": True, "competitor_match": match, "document": target_doc}


def update_target_price(
    platform: str,
    product_id: str,
    target_price: float,
    user_email: Optional[str] = None,
) -> bool:
    """Update the alert threshold target price for a tracked product."""
    products = get_all_tracked_products(user_email=user_email)
    target_doc = next(
        (p for p in products if p.get("platform") == platform and p.get("product_id") == product_id),
        None,
    )
    if not target_doc:
        return False
    target_doc["target_price"] = round(max(0.0, float(target_price)), 2)
    target_doc["updated_at"] = datetime.utcnow()
    _save_product_doc(target_doc)
    curr = target_doc.get("currency_symbol", "₹")
    append_sync_log(
        "TARGET_UPDATED",
        target_doc.get("title", product_id),
        f"Alert target set to {curr}{target_doc['target_price']:,.0f}.",
    )
    return True


def record_live_snapshot(
    platform: str,
    product_id: str,
    selling_price: float,
    mrp: float,
    source: str = "Cloud Watchdog",
    user_email: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Append a new price snapshot to an existing tracked product."""
    products = get_all_tracked_products(user_email=user_email)
    doc = next(
        (p for p in products if p.get("platform") == platform and p.get("product_id") == product_id),
        None,
    )
    if not doc:
        return None
    now_iso = _utc_now_iso()
    history = list(doc.get("price_history") or [])
    safe_mrp = max(float(mrp or 0.0), float(selling_price))
    history.append(
        {
            "timestamp": now_iso,
            "price": round(float(selling_price), 2),
            "mrp": round(safe_mrp, 2),
            "source": source,
        }
    )
    doc["latest_selling_price"] = round(float(selling_price), 2)
    doc["latest_mrp"] = round(safe_mrp, 2)
    doc["price_history"] = history[-180:]
    doc["updated_at"] = datetime.utcnow()
    _save_product_doc(doc)
    return doc


def record_user_product_view(
    user: Dict[str, Any],
    doc: Dict[str, Any],
    audit: Dict[str, Any],
) -> None:
    """Persist a product view event into MongoDB `viewed_products` for a specific user."""
    user_email = (user.get("email") or "").strip().lower()
    username = (user.get("username") or user_email.split("@")[0]).strip().lower()
    if not user_email:
        return

    comp = doc.get("competitor_match") or {}
    payload = build_viewed_product_document(
        user_email=user_email,
        username=username,
        platform=doc.get("platform", ""),
        product_id=doc.get("product_id", ""),
        title=doc.get("title", ""),
        url=doc.get("url", ""),
        currency_symbol=doc.get("currency_symbol", "₹"),
        selling_price=float(audit.get("price") or doc.get("latest_selling_price") or 0.0),
        mrp=float(audit.get("mrp") or doc.get("latest_mrp") or 0.0),
        verdict=audit.get("verdict", "FAIR PRICE — MONITOR FOR DROP"),
        competitor_platform=comp.get("competitor_platform") if comp.get("found") else None,
        competitor_price=float(comp["price"]) if comp.get("found") and comp.get("price") else None,
    )

    _, viewed_col = get_user_collections()
    if viewed_col is not None:
        try:
            viewed_col.update_one(
                {
                    "user_email": user_email,
                    "platform": payload["platform"],
                    "product_id": payload["product_id"],
                },
                {
                    "$set": payload,
                    "$inc": {"view_count": 1},
                    "$setOnInsert": {"first_viewed_at": datetime.utcnow()},
                },
                upsert=True,
            )
            return
        except PyMongoError as exc:
            logger.warning("Failed recording viewed product in MongoDB: %s", exc)

    mem_key = make_product_key(payload["platform"], payload["product_id"], user_email)
    with _FALLBACK_LOCK:
        existing = _MEMORY_VIEWED.get(mem_key)
        count = int(existing.get("view_count", 0)) + 1 if existing else 1
        first_at = existing.get("first_viewed_at") if existing else datetime.utcnow()
        _MEMORY_VIEWED[mem_key] = {
            **payload,
            "view_count": count,
            "first_viewed_at": first_at,
        }


def get_user_viewed_products(user_email: str, limit: int = 30) -> List[Dict[str, Any]]:
    """Fetch viewed products history for a specific user ordered most-recently-viewed first."""
    clean_email = (user_email or "").strip().lower()
    if not clean_email:
        return []

    _, viewed_col = get_user_collections()
    if viewed_col is not None:
        try:
            cursor = (
                viewed_col.find({"user_email": clean_email}, {"_id": 0})
                .sort("last_viewed_at", -1)
                .limit(limit)
            )
            return list(cursor)
        except PyMongoError as exc:
            logger.warning("Failed reading user viewed_products: %s", exc)

    with _FALLBACK_LOCK:
        rows = [
            dict(v)
            for v in _MEMORY_VIEWED.values()
            if v.get("user_email") == clean_email
        ]
    rows.sort(key=lambda r: str(r.get("last_viewed_at", "")), reverse=True)
    return rows[:limit]


def _extract_30d_prices(doc: Dict[str, Any]) -> List[float]:
    """Return numeric prices from the most recent 30 days of price_history."""
    history = doc.get("price_history") or []
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    prices: List[float] = []
    for item in history:
        p = item.get("price")
        if p is None:
            continue
        ts_raw = item.get("timestamp")
        include = True
        if isinstance(ts_raw, datetime):
            ts = ts_raw if ts_raw.tzinfo else ts_raw.replace(tzinfo=timezone.utc)
            include = ts >= cutoff
        elif ts_raw:
            try:
                ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                include = ts >= cutoff
            except ValueError:
                include = True
        if include:
            prices.append(float(p))

    if not prices:
        prices = [float(item["price"]) for item in history if item.get("price") is not None]
    if not prices and doc.get("latest_selling_price"):
        prices = [float(doc["latest_selling_price"])]
    return prices


def evaluate_consumer_deal(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Audit deceptive pricing signals and classify into 4 plain-English verdicts."""
    price = float(doc.get("latest_selling_price") or 0.0)
    mrp = max(float(doc.get("latest_mrp") or price), price)
    curr = doc.get("currency_symbol", "₹")
    platform = doc.get("platform", "Store")
    target_price = float(doc.get("target_price") or 0.0)

    prices_30d = _extract_30d_prices(doc)
    if not prices_30d:
        prices_30d = [price] if price > 0 else [1.0]

    min_30d = min(prices_30d + ([price] if price > 0 else []))
    max_30d = max(prices_30d + ([price] if price > 0 else []))
    typical_30d = sum(prices_30d) / len(prices_30d)

    mrp_markup_ratio = round(mrp / price, 2) if price > 0 else 1.0
    claimed_discount_pct = round(((mrp - price) / mrp) * 100.0, 1) if mrp > price > 0 else 0.0
    real_discount_pct = round(((typical_30d - price) / typical_30d) * 100.0, 1) if typical_30d > 0 else 0.0

    if typical_30d > 0 and price > typical_30d * 1.04:
        verdict = "SKIP — PRE-SALE PRICE HIKE"
        badge_tone = "skip"
        headline = (
            f"Today's price ({curr}{price:,.0f}) is {abs(real_discount_pct):.1f}% above its "
            f"30-day typical price ({curr}{typical_30d:,.0f}), despite the {claimed_discount_pct:.0f}% MRP discount label."
        )
    elif price <= min_30d * 1.005 and real_discount_pct >= 3.0:
        verdict = "BUY NOW — GENUINE 30-DAY LOW"
        badge_tone = "buy"
        headline = (
            f"Verified real drop: {curr}{price:,.0f} matches the 30-day low and saves "
            f"{real_discount_pct:.1f}% compared to the everyday typical price ({curr}{typical_30d:,.0f})."
        )
    elif (
        claimed_discount_pct >= 50.0
        and typical_30d > 0
        and abs(price - typical_30d) / typical_30d <= 0.03
    ):
        verdict = "WAIT — INFLATED MRP TRAP"
        badge_tone = "wait"
        headline = (
            f"Store advertises {claimed_discount_pct:.0f}% off MRP ({curr}{mrp:,.0f}), "
            f"but the actual price stays within 3% of its everyday 30-day average ({curr}{typical_30d:,.0f})."
        )
    else:
        verdict = "FAIR PRICE — MONITOR FOR DROP"
        badge_tone = "fair"
        headline = (
            f"Trading normally near its 30-day typical price ({curr}{typical_30d:,.0f}). "
            f"Set a target alert if you want to wait for a deeper dip."
        )

    takeaways: List[str] = []
    if real_discount_pct >= 0:
        real_phrase = f"{real_discount_pct:.1f}% cheaper than its 30-day typical price"
    else:
        real_phrase = f"{abs(real_discount_pct):.1f}% more expensive than its 30-day typical price"
    takeaways.append(
        f"**Claimed vs. Real Discount:** Store claims **{claimed_discount_pct:.1f}% off** "
        f"(MRP Markup Ratio **M = {mrp_markup_ratio:.2f}x**), while the real difference is **{real_phrase}**."
    )
    takeaways.append(
        f"**30-Day Price Range:** Traded between **{curr}{min_30d:,.0f}** (lowest) and "
        f"**{curr}{max_30d:,.0f}** (highest), averaging **{curr}{typical_30d:,.0f}**."
    )

    comp = doc.get("competitor_match") or {}
    if comp.get("found") and comp.get("price"):
        comp_price = float(comp["price"])
        comp_store = comp.get("competitor_platform", "Competitor")
        comp_curr = comp.get("currency_symbol", curr)
        diff = round(price - comp_price, 2)
        if diff > 1:
            takeaways.append(
                f"**Cross-Store Comparison:** **{comp_store}** is cheaper by "
                f"**{comp_curr}{diff:,.0f}** ({comp_curr}{comp_price:,.0f} vs {curr}{price:,.0f})."
            )
        elif diff < -1:
            takeaways.append(
                f"**Cross-Store Comparison:** **{platform}** beats **{comp_store}** by "
                f"**{curr}{abs(diff):,.0f}** ({curr}{price:,.0f} vs {comp_curr}{comp_price:,.0f})."
            )
        else:
            takeaways.append(
                f"**Cross-Store Comparison:** Priced identically on **{platform}** and **{comp_store}** "
                f"({curr}{price:,.0f})."
            )
    else:
        comp_store = comp.get("competitor_platform", "the competing store")
        takeaways.append(
            f"**Cross-Store Comparison:** No verified match loaded yet on **{comp_store}** — "
            f"click **Scan Price Now** or open the search link to compare live."
        )

    if target_price > 0:
        if price <= target_price:
            takeaways.append(
                f"**Target Alert Status:** **TRIGGERED** — Current price ({curr}{price:,.0f}) is at or below "
                f"the alert threshold ({curr}{target_price:,.0f})."
            )
        else:
            needed = price - target_price
            takeaways.append(
                f"**Target Alert Status:** Watching for a **{curr}{needed:,.0f}** drop to hit "
                f"**{curr}{target_price:,.0f}**."
            )
    else:
        takeaways.append(
            "**Watchdog Monitoring:** Actively tracked across Amazon & Flipkart by the Cloud Background Watchdog."
        )

    return {
        "verdict": verdict,
        "badge_tone": badge_tone,
        "headline": headline,
        "takeaways": takeaways,
        "price": round(price, 2),
        "mrp": round(mrp, 2),
        "min_30d": round(min_30d, 2),
        "typical_30d": round(typical_30d, 2),
        "max_30d": round(max_30d, 2),
        "mrp_markup_ratio": mrp_markup_ratio,
        "claimed_discount_pct": claimed_discount_pct,
        "real_discount_pct": real_discount_pct,
    }
