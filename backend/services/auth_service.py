"""Compulsory user authentication service (Sign Up / Sign In) for PricePhantom.

Uses bcrypt password hashing and persists user documents matching USER_JSON_SCHEMA
in the MongoDB Atlas `users` collection.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any, Dict, Optional

import bcrypt
import streamlit as st
from pymongo.errors import DuplicateKeyError, PyMongoError

from backend.database.connection import get_db
from backend.database.models import build_user_document, setup_user_collection

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,30}$")
_MOBILE_RE = re.compile(r"^[+\d\s()-]{7,20}$")


def _hash_bcrypt(password: str) -> str:
    """Return a bcrypt-hashed UTF-8 password string."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_bcrypt(password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


def _public_user_dict(record: Dict[str, Any]) -> Dict[str, Any]:
    """Strip sensitive password fields before storing in session state."""
    return {
        "name": record.get("name", "Consumer"),
        "username": record.get("username", ""),
        "email": record.get("email", ""),
        "status": record.get("status", "active"),
        "mobile": record.get("mobile"),
        "audit_quota": dict(
            record.get("audit_quota")
            or {
                "max_tracked_products": 50,
                "current_tracked": 0,
                "check_interval_days": 1,
            }
        ),
        "created_at": record.get("created_at"),
        "last_login_at": record.get("last_login_at"),
    }


def register_user(
    name: str,
    username: str,
    email: str,
    password: str,
    confirm_password: str,
    mobile: Optional[str] = None,
) -> Dict[str, Any]:
    """Register a new user in MongoDB `users` enforcing USER_JSON_SCHEMA."""
    clean_name = (name or "").strip()
    clean_username = (username or "").strip().lower()
    clean_email = (email or "").strip().lower()
    clean_mobile = mobile.strip() if isinstance(mobile, str) and mobile.strip() else None

    if not (2 <= len(clean_name) <= 60):
        return {"ok": False, "error": "Full name must be between 2 and 60 characters."}
    if not _USERNAME_RE.match(clean_username):
        return {
            "ok": False,
            "error": "Username must be 3-30 characters (letters, numbers, or underscores only).",
        }
    if not _EMAIL_RE.match(clean_email):
        return {"ok": False, "error": "Please enter a valid email address."}
    if clean_mobile and not _MOBILE_RE.match(clean_mobile):
        return {"ok": False, "error": "Please enter a valid mobile number (or leave it blank)."}
    if len(password or "") < 6:
        return {"ok": False, "error": "Password must be at least 6 characters long."}
    if password != confirm_password:
        return {"ok": False, "error": "Password and Confirm Password do not match."}

    db = get_db()
    if db is None:
        return {
            "ok": False,
            "error": "Database connection unavailable. Please verify MONGO_URI in .env.",
        }

    ok_setup, setup_msg = setup_user_collection(db)
    if not ok_setup:
        logger.warning("users collection setup warning: %s", setup_msg)

    users_col = db["users"]
    try:
        if users_col.find_one({"email": clean_email}, {"_id": 1}):
            return {"ok": False, "error": "An account with this email already exists."}
        if users_col.find_one({"username": clean_username}, {"_id": 1}):
            return {"ok": False, "error": "This username is already taken."}

        hashed_pw = _hash_bcrypt(password)
        user_doc = build_user_document(
            name=clean_name,
            username=clean_username,
            email=clean_email,
            hashed_password=hashed_pw,
            mobile=clean_mobile,
        )
        # Set initial last_login_at on registration sign-in
        now = datetime.utcnow()
        user_doc["last_login_at"] = now
        user_doc["updated_at"] = now

        users_col.insert_one(dict(user_doc))
        return {"ok": True, "user": _public_user_dict(user_doc)}
    except DuplicateKeyError:
        return {"ok": False, "error": "Email or username is already registered."}
    except PyMongoError as exc:
        logger.error("MongoDB register_user error: %s", exc)
        return {"ok": False, "error": f"Database error during registration: {exc}"}


def authenticate_user(identifier: str, password: str) -> Dict[str, Any]:
    """Authenticate an existing user by email or username against MongoDB `users`."""
    clean_id = (identifier or "").strip().lower()
    if not clean_id or not password:
        return {"ok": False, "error": "Please enter your email/username and password."}

    db = get_db()
    if db is None:
        return {
            "ok": False,
            "error": "Database connection unavailable. Cannot verify account right now.",
        }

    try:
        users_col = db["users"]
        record = users_col.find_one(
            {"$or": [{"email": clean_id}, {"username": clean_id}]},
            {"_id": 0},
        )
        if not record:
            return {"ok": False, "error": "No account found matching that email or username."}

        status = record.get("status", "active")
        if status in ("frozen", "blocked"):
            return {
                "ok": False,
                "error": f"Your account is currently {status}. Please contact support.",
            }

        stored_hash = record.get("password") or ""
        if not _verify_bcrypt(password, stored_hash):
            return {"ok": False, "error": "Incorrect password. Please try again."}

        now = datetime.utcnow()
        users_col.update_one(
            {"email": record["email"]},
            {"$set": {"last_login_at": now, "updated_at": now}},
        )
        record["last_login_at"] = now
        return {"ok": True, "user": _public_user_dict(record)}
    except PyMongoError as exc:
        logger.error("MongoDB authenticate_user error: %s", exc)
        return {"ok": False, "error": f"Database error during login: {exc}"}


def sync_user_tracked_count(user_email: str, tracked_count: int) -> None:
    """Update audit_quota.current_tracked in MongoDB `users` and session state."""
    clean_email = (user_email or "").strip().lower()
    if not clean_email:
        return
    now = datetime.utcnow()
    safe_count = max(0, int(tracked_count))

    db = get_db()
    if db is not None:
        try:
            db["users"].update_one(
                {"email": clean_email},
                {
                    "$set": {
                        "audit_quota.current_tracked": safe_count,
                        "updated_at": now,
                    }
                },
            )
        except PyMongoError as exc:
            logger.warning("Failed updating user audit_quota.current_tracked: %s", exc)

    try:
        auth_user = st.session_state.get("auth_user")
        if isinstance(auth_user, dict) and auth_user.get("email", "").lower() == clean_email:
            quota = dict(auth_user.get("audit_quota") or {})
            quota["current_tracked"] = safe_count
            auth_user["audit_quota"] = quota
            st.session_state["auth_user"] = auth_user
    except Exception:
        pass
