"""Autonomous cloud background worker for PricePhantom.

Runs a singleton daemon thread (cached via @st.cache_resource) that periodically
audits all tracked MongoDB watchlist products, records new price snapshots, logs
watchdog activity, and dispatches SSL email alerts when target prices are met.
"""

from __future__ import annotations

import logging
import os
import smtplib
import ssl
import threading
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any, Dict, Optional

import streamlit as st

from backend.services.auditor_service import (
    append_sync_log,
    get_all_tracked_products,
    record_live_snapshot,
)
from backend.services.scraper_service import audit_product_url

logger = logging.getLogger(__name__)

_STATE_LOCK = threading.Lock()
_SYNC_RUN_LOCK = threading.Lock()
_WORKER_STATE: Dict[str, Any] = {
    "status": "ACTIVE",
    "interval_sec": 3600,
    "started_at": None,
    "last_run_at": None,
    "next_run_at": None,
    "total_cycles": 0,
    "last_summary": "Awaiting first sync cycle.",
}


def get_sync_interval_sec() -> int:
    """Read CLOUD_SYNC_INTERVAL_SEC from environment (default 3600s, min 60s)."""
    raw = os.getenv("CLOUD_SYNC_INTERVAL_SEC", "3600").strip()
    try:
        val = int(raw)
        return max(60, val)
    except ValueError:
        return 3600


def _smtp_is_configured() -> bool:
    """Check whether SMTP SSL credentials and recipient exist in .env."""
    required = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "ALERT_TO_EMAIL")
    return all(bool(os.getenv(k, "").strip()) for k in required)


def send_price_alert_email(
    product_title: str,
    platform: str,
    product_url: str,
    currency_symbol: str,
    selling_price: float,
    target_price: float,
) -> bool:
    """Send an SSL email alert via smtplib.SMTP_SSL when selling_price <= target_price."""
    if not _smtp_is_configured():
        return False

    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port_raw = os.getenv("SMTP_PORT", "465").strip() or "465"
    try:
        smtp_port = int(smtp_port_raw)
    except ValueError:
        smtp_port = 465

    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    to_email = os.getenv("ALERT_TO_EMAIL", "").strip()

    msg = EmailMessage()
    msg["Subject"] = f"[PricePhantom Alert] Price Drop: {currency_symbol}{selling_price:,.0f} on {platform}"
    msg["From"] = smtp_user
    msg["To"] = to_email
    msg.set_content(
        "\n".join(
            [
                "PricePhantom Cloud Watchdog detected a target price match!",
                "",
                f"Product : {product_title}",
                f"Store   : {platform}",
                f"Live Price   : {currency_symbol}{selling_price:,.2f}",
                f"Target Alert : {currency_symbol}{target_price:,.2f}",
                f"Product URL  : {product_url}",
                "",
                "Audit complete. Open your PricePhantom dashboard to verify 30-day deal intelligence.",
            ]
        )
    )

    try:
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(smtp_host, smtp_port, context=context, timeout=15) as server:
            server.login(smtp_user, smtp_password)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("Failed sending SMTP_SSL price alert: %s", exc)
        append_sync_log(
            "EMAIL_ALERT_FAILED",
            product_title,
            f"SMTP_SSL error: {exc}",
        )
        return False


def run_sync_cycle_now(trigger: str = "Manual") -> Dict[str, Any]:
    """Iterate through all tracked products, append live snapshots, and evaluate alerts."""
    if not _SYNC_RUN_LOCK.acquire(blocking=False):
        return {
            "ok": False,
            "message": "A cloud sync cycle is already in progress.",
            "updated": 0,
            "alerts_sent": 0,
        }

    try:
        products = get_all_tracked_products()
        updated_count = 0
        failed_count = 0
        alerts_sent = 0

        for item in products:
            url = item.get("url", "")
            platform = item.get("platform", "")
            product_id = item.get("product_id", "")
            title = item.get("title", product_id)
            target_price = float(item.get("target_price") or 0.0)
            curr = item.get("currency_symbol", "₹")

            if not url:
                continue

            scraped = audit_product_url(url)
            if not scraped.get("ok"):
                failed_count += 1
                append_sync_log(
                    "SYNC_SKIPPED",
                    title,
                    f"[{trigger}] {scraped.get('error') or 'Live fetch unavailable.'}",
                )
                continue

            live_price = float(scraped["selling_price"])
            live_mrp = float(scraped["mrp"])
            record_live_snapshot(
                platform=platform,
                product_id=product_id,
                selling_price=live_price,
                mrp=live_mrp,
                source=f"Cloud Watchdog ({trigger})",
                user_email=item.get("user_email"),
            )
            updated_count += 1

            if target_price > 0 and live_price <= target_price:
                sent = send_price_alert_email(
                    product_title=title,
                    platform=platform,
                    product_url=url,
                    currency_symbol=curr,
                    selling_price=live_price,
                    target_price=target_price,
                )
                if sent:
                    alerts_sent += 1
                    append_sync_log(
                        "EMAIL_ALERT_SENT",
                        title,
                        f"Sent SMTP_SSL alert: {curr}{live_price:,.0f} <= target {curr}{target_price:,.0f}.",
                    )
                else:
                    append_sync_log(
                        "TARGET_HIT",
                        title,
                        f"Target hit ({curr}{live_price:,.0f} <= {curr}{target_price:,.0f}); SMTP not configured.",
                    )

        now = datetime.now(timezone.utc)
        interval = get_sync_interval_sec()
        summary = (
            f"[{trigger}] Synced {updated_count}/{len(products)} products "
            f"({failed_count} skipped, {alerts_sent} email alerts)."
        )
        append_sync_log("CLOUD_SYNC_CYCLE", "All Watchlist Products", summary)

        with _STATE_LOCK:
            _WORKER_STATE["interval_sec"] = interval
            _WORKER_STATE["last_run_at"] = now.isoformat()
            _WORKER_STATE["next_run_at"] = (now + timedelta(seconds=interval)).isoformat()
            _WORKER_STATE["total_cycles"] += 1
            _WORKER_STATE["last_summary"] = summary

        return {
            "ok": True,
            "message": summary,
            "updated": updated_count,
            "failed": failed_count,
            "alerts_sent": alerts_sent,
        }
    finally:
        _SYNC_RUN_LOCK.release()


def _worker_loop() -> None:
    """Daemon loop waking every CLOUD_SYNC_INTERVAL_SEC."""
    while True:
        interval = get_sync_interval_sec()
        next_run = datetime.now(timezone.utc) + timedelta(seconds=interval)
        with _STATE_LOCK:
            _WORKER_STATE["interval_sec"] = interval
            _WORKER_STATE["next_run_at"] = next_run.isoformat()
        time.sleep(interval)
        try:
            run_sync_cycle_now(trigger="Scheduled Daemon")
        except Exception as exc:
            logger.exception("Unhandled error inside cloud worker loop: %s", exc)


@st.cache_resource
def start_cloud_worker() -> Dict[str, Any]:
    """Start the singleton autonomous background watchdog daemon thread."""
    interval = get_sync_interval_sec()
    now = datetime.now(timezone.utc)
    with _STATE_LOCK:
        _WORKER_STATE["status"] = "ACTIVE"
        _WORKER_STATE["interval_sec"] = interval
        _WORKER_STATE["started_at"] = now.isoformat()
        _WORKER_STATE["next_run_at"] = (now + timedelta(seconds=interval)).isoformat()

    thread = threading.Thread(
        target=_worker_loop,
        name="PricePhantomCloudWatchdog",
        daemon=True,
    )
    thread.start()
    append_sync_log(
        "DAEMON_STARTED",
        "Cloud Watchdog",
        f"Autonomous watchdog active (sync interval: {interval}s).",
    )
    return {"thread_name": thread.name, "started_at": now.isoformat(), "interval_sec": interval}


def get_worker_status() -> Dict[str, Any]:
    """Return a snapshot of the cloud worker's current runtime status."""
    with _STATE_LOCK:
        return dict(_WORKER_STATE)
