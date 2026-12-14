"""Target-price alert persistence using MongoDB `price_alerts` collection.

Stores user alerts separately from `users` and `audited_products` so existing
$jsonSchema validators remain untouched, with automatic st.session_state fallback
when MongoDB is offline.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

import streamlit as st
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from backend.database.connection import get_db

logger = logging.getLogger(__name__)


def _get_session_alerts() -> List[Dict[str, Any]]:
    try:
        if "fallback_price_alerts" not in st.session_state:
            st.session_state["fallback_price_alerts"] = []
        return st.session_state["fallback_price_alerts"]
    except Exception:
        return []


def create_price_alert(
    user_email: str,
    product_id: str,
    title: str,
    platform: str,
    target_price: float,
    current_price: float,
) -> Dict[str, Any]:
    """Save or update a target-price alert in MongoDB `price_alerts`."""
    clean_email = (user_email or "").strip().lower()
    if not clean_email:
        return {"ok": False, "error": "User email is required to save alerts."}
    safe_target = round(float(target_price), 2)
    safe_current = round(float(current_price), 2)
    if safe_target <= 0:
        return {"ok": False, "error": "Target price must be greater than zero."}

    alert_id = str(uuid.uuid4())[:12]
    doc = {
        "alert_id": alert_id,
        "user_email": clean_email,
        "product_id": str(product_id),
        "title": str(title),
        "platform": str(platform),
        "target_price": safe_target,
        "current_price": safe_current,
        "triggered": bool(safe_current > 0 and safe_current <= safe_target),
        "created_at": datetime.now(timezone.utc),
    }

    db = get_db()
    if db is not None:
        try:
            col = db["price_alerts"]
            col.update_one(
                {
                    "user_email": clean_email,
                    "platform": doc["platform"],
                    "product_id": doc["product_id"],
                },
                {"$set": doc},
                upsert=True,
            )
            return {"ok": True, "alert": doc}
        except PyMongoError as exc:
            logger.warning("Failed saving price alert to MongoDB: %s", exc)

    alerts = _get_session_alerts()
    alerts[:] = [
        a
        for a in alerts
        if not (
            a.get("user_email") == clean_email
            and a.get("platform") == doc["platform"]
            and a.get("product_id") == doc["product_id"]
        )
    ]
    alerts.insert(0, doc)
    return {"ok": True, "alert": doc}


def list_user_price_alerts(
    user_email: str,
    live_prices_by_key: Dict[str, float] | None = None,
) -> List[Dict[str, Any]]:
    """Return all alerts for a user, refreshing `triggered` status against live prices."""
    clean_email = (user_email or "").strip().lower()
    if not clean_email:
        return []

    rows: List[Dict[str, Any]] = []
    db = get_db()
    if db is not None:
        try:
            col = db["price_alerts"]
            rows = list(
                col.find({"user_email": clean_email}, {"_id": 0}).sort("created_at", DESCENDING)
            )
        except PyMongoError as exc:
            logger.warning("Failed reading price_alerts from MongoDB: %s", exc)
            rows = list(a for a in _get_session_alerts() if a.get("user_email") == clean_email)
    else:
        rows = [dict(a) for a in _get_session_alerts() if a.get("user_email") == clean_email]

    if live_prices_by_key:
        for row in rows:
            k = f"{row.get('platform')}::{row.get('product_id')}"
            if k in live_prices_by_key:
                live_p = float(live_prices_by_key[k])
                row["current_price"] = round(live_p, 2)
                row["triggered"] = live_p <= float(row.get("target_price") or 0.0)
    return rows


def delete_price_alert(user_email: str, platform: str, product_id: str) -> bool:
    """Delete an active or resolved alert from `price_alerts`."""
    clean_email = (user_email or "").strip().lower()
    if not clean_email:
        return False

    db = get_db()
    if db is not None:
        try:
            res = db["price_alerts"].delete_many(
                {
                    "user_email": clean_email,
                    "platform": platform,
                    "product_id": product_id,
                }
            )
            if res.deleted_count > 0:
                return True
        except PyMongoError as exc:
            logger.warning("Failed deleting alert from MongoDB: %s", exc)

    alerts = _get_session_alerts()
    before = len(alerts)
    alerts[:] = [
        a
        for a in alerts
        if not (
            a.get("user_email") == clean_email
            and a.get("platform") == platform
            and a.get("product_id") == product_id
        )
    ]
    return len(alerts) < before
