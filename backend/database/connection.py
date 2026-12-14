"""MongoDB Atlas connection manager for PricePhantom."""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any, Optional, Tuple

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import PyMongoError

try:
    import certifi
    _CA_FILE = certifi.where()
except ImportError:
    _CA_FILE = None

from backend.database.models import setup_all_collections

logger = logging.getLogger(__name__)

# Search PricePhantom/.env first, then parent directory
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
for _env_file in (_PROJECT_ROOT / ".env", _PROJECT_ROOT.parent / ".env"):
    if _env_file.exists():
        load_dotenv(dotenv_path=_env_file, override=True)
        break
else:
    load_dotenv(override=True)

_DB_LOCK = threading.Lock()
_CACHED_CLIENT: Optional[MongoClient] = None
_CACHED_DB: Optional[Database] = None
_LAST_ERROR: Optional[str] = None
_INDEXES_READY = False


def _get_config() -> Tuple[str, str]:
    """Return configured MONGO_URI and DATABASE_NAME."""
    mongo_uri = (
        os.getenv("MONGO_URI", "").strip()
        or os.getenv("MONGODB_URI", "").strip()
    )
    db_name = (
        os.getenv("DATABASE_NAME", "").strip()
        or os.getenv("DB_NAME", "").strip()
        or "price_simulator_db"
    )
    return mongo_uri, db_name


def _ensure_indexes(db: Database) -> None:
    """Apply $jsonSchema validators and indexes on all PricePhantom collections."""
    global _INDEXES_READY
    if _INDEXES_READY:
        return
    try:
        setup_all_collections(db)
        _INDEXES_READY = True
    except PyMongoError as exc:
        logger.warning("Could not initialize MongoDB schemas/indexes: %s", exc)


def get_db(force_reconnect: bool = False) -> Optional[Database]:
    """Return a cached MongoDB Database instance, or None if unavailable."""
    global _CACHED_CLIENT, _CACHED_DB, _LAST_ERROR, _INDEXES_READY

    with _DB_LOCK:
        if _CACHED_DB is not None and not force_reconnect:
            return _CACHED_DB

        mongo_uri, db_name = _get_config()
        if not mongo_uri:
            _LAST_ERROR = "MONGO_URI not found in .env"
            _CACHED_CLIENT = None
            _CACHED_DB = None
            return None

        if force_reconnect and _CACHED_CLIENT is not None:
            try:
                _CACHED_CLIENT.close()
            except PyMongoError:
                pass
            _CACHED_CLIENT = None
            _CACHED_DB = None
            _INDEXES_READY = False

        try:
            client_kwargs: dict[str, Any] = {
                "serverSelectionTimeoutMS": 15000,
                "connectTimeoutMS": 15000,
                "socketTimeoutMS": 20000,
                "retryWrites": True,
            }
            if mongo_uri.startswith("mongodb+srv://") and _CA_FILE:
                client_kwargs["tlsCAFile"] = _CA_FILE

            client = MongoClient(mongo_uri, **client_kwargs)
            client.admin.command("ping")
            db = client[db_name]
            _ensure_indexes(db)
            _CACHED_CLIENT = client
            _CACHED_DB = db
            _LAST_ERROR = None
            return _CACHED_DB
        except (PyMongoError, ValueError, OSError) as exc:
            _LAST_ERROR = str(exc)
            _CACHED_CLIENT = None
            _CACHED_DB = None
            logger.warning("MongoDB Atlas connection failed: %s", exc)
            return None


def get_collections() -> Tuple[Optional[Collection], Optional[Collection]]:
    """Return (audited_products, cloud_sync_logs) collections or (None, None)."""
    db = get_db()
    if db is None:
        return None, None
    return db["audited_products"], db["cloud_sync_logs"]


def get_user_collections() -> Tuple[Optional[Collection], Optional[Collection]]:
    """Return (users, viewed_products) collections or (None, None)."""
    db = get_db()
    if db is None:
        return None, None
    return db["users"], db["viewed_products"]


def get_db_status() -> dict[str, Any]:
    """Return connection status metadata for the dashboard status indicator."""
    _, db_name = _get_config()
    db = get_db()
    return {
        "connected": db is not None,
        "db_name": db_name,
        "error": _LAST_ERROR,
    }


if __name__ == "__main__":
    print(get_db_status())