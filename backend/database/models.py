"""MongoDB $jsonSchema models, collection setup, and document builders for PricePhantom."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database
from pymongo.errors import OperationFailure, PyMongoError

# =====================================================================
# MONGO $jsonSchema: Users Collection (Enforces Mandatory User Fields)
# =====================================================================
USER_JSON_SCHEMA: Dict[str, Any] = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": [
            "name",
            "username",
            "email",
            "password",
            "status",
            "audit_quota",
            "created_at",
        ],
        "properties": {
            "_id": {"bsonType": "objectId"},
            "name": {
                "bsonType": "string",
                "minLength": 2,
                "maxLength": 60,
                "description": "Full name must be 2 to 60 characters.",
            },
            "username": {
                "bsonType": "string",
                "pattern": "^[a-zA-Z0-9_]{3,30}$",
                "description": "Username must be 3-30 alphanumeric characters or underscores.",
            },
            "email": {
                "bsonType": "string",
                "pattern": "^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$",
                "description": "Valid email address.",
            },
            "password": {
                "bsonType": "string",
                "description": "Bcrypt-hashed password string.",
            },
            "status": {
                "enum": ["active", "warned", "frozen", "blocked"],
                "description": "Account status flag.",
            },
            "audit_quota": {
                "bsonType": "object",
                "required": [
                    "max_tracked_products",
                    "current_tracked",
                    "check_interval_days",
                ],
                "properties": {
                    "max_tracked_products": {"bsonType": "int", "minimum": 1},
                    "current_tracked": {"bsonType": "int", "minimum": 0},
                    "check_interval_days": {"bsonType": "int", "minimum": 1},
                },
            },
            "created_at": {
                "bsonType": "date",
                "description": "Account registration timestamp.",
            },
            "mobile": {"bsonType": ["string", "null"]},
            "last_login_at": {"bsonType": ["date", "null"]},
            "updated_at": {"bsonType": ["date", "null"]},
        },
    }
}

# =====================================================================
# MONGO $jsonSchema: Audited Products Collection
# =====================================================================
PRODUCT_JSON_SCHEMA: Dict[str, Any] = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": [
            "user_email",
            "platform",
            "product_id",
            "title",
            "url",
            "currency_symbol",
            "latest_selling_price",
            "latest_mrp",
            "price_history",
            "created_at",
            "updated_at",
        ],
        "properties": {
            "_id": {"bsonType": "objectId"},
            "user_email": {
                "bsonType": "string",
                "description": "Owner email address for this tracked product.",
            },
            "username": {"bsonType": ["string", "null"]},
            "platform": {
                "bsonType": "string",
                "minLength": 2,
                "description": "Marketplace name (e.g., Amazon India, Flipkart).",
            },
            "product_id": {
                "bsonType": "string",
                "minLength": 1,
                "description": "Canonical ASIN or Flipkart PID.",
            },
            "title": {"bsonType": "string", "minLength": 1},
            "url": {"bsonType": "string", "minLength": 4},
            "image_url": {"bsonType": ["string", "null"]},
            "currency_symbol": {"bsonType": "string", "minLength": 1},
            "target_price": {"bsonType": ["double", "int", "null"], "minimum": 0},
            "latest_selling_price": {"bsonType": ["double", "int"], "minimum": 0},
            "latest_mrp": {"bsonType": ["double", "int"], "minimum": 0},
            "competitor_match": {"bsonType": ["object", "null"]},
            "price_history": {
                "bsonType": "array",
                "items": {
                    "bsonType": "object",
                    "required": ["timestamp", "price", "mrp"],
                    "properties": {
                        "timestamp": {"bsonType": ["string", "date"]},
                        "price": {"bsonType": ["double", "int"], "minimum": 0},
                        "mrp": {"bsonType": ["double", "int"], "minimum": 0},
                        "source": {"bsonType": ["string", "null"]},
                    },
                },
            },
            "created_at": {"bsonType": ["date", "string"]},
            "updated_at": {"bsonType": ["date", "string"]},
        },
    }
}

# =====================================================================
# MONGO $jsonSchema: User Viewed Products History Collection
# =====================================================================
VIEWED_PRODUCT_JSON_SCHEMA: Dict[str, Any] = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": [
            "user_email",
            "username",
            "platform",
            "product_id",
            "title",
            "url",
            "currency_symbol",
            "selling_price",
            "mrp",
            "verdict",
            "view_count",
            "first_viewed_at",
            "last_viewed_at",
        ],
        "properties": {
            "_id": {"bsonType": "objectId"},
            "user_email": {"bsonType": "string"},
            "username": {"bsonType": "string"},
            "platform": {"bsonType": "string"},
            "product_id": {"bsonType": "string"},
            "title": {"bsonType": "string"},
            "url": {"bsonType": "string"},
            "currency_symbol": {"bsonType": "string"},
            "selling_price": {"bsonType": ["double", "int"], "minimum": 0},
            "mrp": {"bsonType": ["double", "int"], "minimum": 0},
            "verdict": {"bsonType": "string"},
            "competitor_platform": {"bsonType": ["string", "null"]},
            "competitor_price": {"bsonType": ["double", "int", "null"]},
            "view_count": {"bsonType": "int", "minimum": 1},
            "first_viewed_at": {"bsonType": "date"},
            "last_viewed_at": {"bsonType": "date"},
        },
    }
}


def _apply_collection_schema(
    db: Database,
    name: str,
    schema: Dict[str, Any],
) -> None:
    """Create collection with $jsonSchema or update validator via collMod."""
    if name not in db.list_collection_names():
        db.create_collection(name, validator=schema)
    else:
        try:
            db.command("collMod", name, validator=schema, validationLevel="moderate")
        except OperationFailure:
            pass


def setup_user_collection(db: Database) -> Tuple[bool, str]:
    """Apply schema validation and verify unique indexes on `users`."""
    try:
        _apply_collection_schema(db, "users", USER_JSON_SCHEMA)
        users_col = db["users"]

        for field in ("email", "username"):
            try:
                users_col.create_index(field, unique=True)
            except OperationFailure as op_err:
                if op_err.code != 85:
                    raise op_err

        return True, "users collection verified"
    except PyMongoError as p_err:
        return False, str(p_err)
    except Exception as err:
        return False, str(err)


def setup_product_collection(db: Database) -> Tuple[bool, str]:
    """Apply schema validation and verify global indexes on `audited_products`."""
    try:
        _apply_collection_schema(db, "audited_products", PRODUCT_JSON_SCHEMA)
        col = db["audited_products"]

        # Drop per-user unique index so audited products are shared globally
        existing_indexes = col.index_information()
        if "uniq_user_platform_product_id" in existing_indexes:
            try:
                col.drop_index("uniq_user_platform_product_id")
            except OperationFailure:
                pass

        # Deduplicate any prior per-user duplicates on (platform, product_id)
        seen_pairs: set[tuple[str, str]] = set()
        for doc in col.find({}, {"_id": 1, "platform": 1, "product_id": 1}).sort("updated_at", DESCENDING):
            pair = (str(doc.get("platform", "")), str(doc.get("product_id", "")))
            if pair in seen_pairs:
                col.delete_one({"_id": doc["_id"]})
            else:
                seen_pairs.add(pair)

        try:
            col.create_index(
                [("platform", ASCENDING), ("product_id", ASCENDING)],
                unique=True,
                name="uniq_platform_product_id",
            )
        except OperationFailure as op_err:
            if op_err.code != 85:
                raise op_err

        col.create_index([("updated_at", DESCENDING)], name="idx_updated_at_desc")
        return True, "audited_products collection verified"
    except PyMongoError as p_err:
        return False, str(p_err)
    except Exception as err:
        return False, str(err)


def setup_viewed_products_collection(db: Database) -> Tuple[bool, str]:
    """Apply schema validation and verify indexes on `viewed_products`."""
    try:
        _apply_collection_schema(db, "viewed_products", VIEWED_PRODUCT_JSON_SCHEMA)
        col = db["viewed_products"]

        try:
            col.create_index(
                [
                    ("user_email", ASCENDING),
                    ("platform", ASCENDING),
                    ("product_id", ASCENDING),
                ],
                unique=True,
                name="uniq_viewed_user_platform_product",
            )
        except OperationFailure as op_err:
            if op_err.code != 85:
                raise op_err

        col.create_index(
            [("user_email", ASCENDING), ("last_viewed_at", DESCENDING)],
            name="idx_viewed_user_recent",
        )
        return True, "viewed_products collection verified"
    except PyMongoError as p_err:
        return False, str(p_err)
    except Exception as err:
        return False, str(err)


def setup_all_collections(db: Database) -> Dict[str, Tuple[bool, str]]:
    """Verify schemas and indexes across all PricePhantom collections."""
    results = {
        "users": setup_user_collection(db),
        "audited_products": setup_product_collection(db),
        "viewed_products": setup_viewed_products_collection(db),
    }
    try:
        db["cloud_sync_logs"].create_index(
            [("timestamp", DESCENDING)],
            name="idx_sync_timestamp_desc",
        )
        results["cloud_sync_logs"] = (True, "cloud_sync_logs verified")
    except PyMongoError as exc:
        results["cloud_sync_logs"] = (False, str(exc))
    return results


def build_user_document(
    name: str,
    username: str,
    email: str,
    hashed_password: str,
    mobile: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a user document matching USER_JSON_SCHEMA."""
    now = datetime.utcnow()
    clean_mobile = mobile.strip() if isinstance(mobile, str) and mobile.strip() else None
    return {
        "name": name.strip(),
        "username": username.strip().lower(),
        "email": email.strip().lower(),
        "password": hashed_password,
        "status": "active",
        "email_verified": False,
        "mobile": clean_mobile,
        "audit_quota": {
            "max_tracked_products": 50,
            "current_tracked": 0,
            "check_interval_days": 1,
        },
        "created_at": now,
        "last_login_at": None,
        "updated_at": now,
    }


def build_product_document(
    user_email: str,
    username: Optional[str],
    platform: str,
    product_id: str,
    title: str,
    url: str,
    currency_symbol: str,
    selling_price: float,
    mrp: float,
    price_history: List[Dict[str, Any]],
    image_url: Optional[str] = "",
    target_price: float = 0.0,
    competitor_match: Optional[Dict[str, Any]] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build a product document matching PRODUCT_JSON_SCHEMA."""
    now = datetime.utcnow()
    return {
        "user_email": user_email.strip().lower(),
        "username": username.strip().lower() if username else None,
        "platform": platform,
        "product_id": product_id,
        "title": title,
        "url": url,
        "image_url": image_url or "",
        "currency_symbol": currency_symbol or "₹",
        "target_price": round(float(target_price or 0.0), 2),
        "latest_selling_price": round(float(selling_price), 2),
        "latest_mrp": round(float(max(mrp, selling_price)), 2),
        "competitor_match": competitor_match,
        "price_history": price_history,
        "created_at": created_at or now,
        "updated_at": now,
    }


def build_viewed_product_document(
    user_email: str,
    username: str,
    platform: str,
    product_id: str,
    title: str,
    url: str,
    currency_symbol: str,
    selling_price: float,
    mrp: float,
    verdict: str,
    competitor_platform: Optional[str] = None,
    competitor_price: Optional[float] = None,
) -> Dict[str, Any]:
    """Build a viewed-product fields payload matching VIEWED_PRODUCT_JSON_SCHEMA."""
    return {
        "user_email": user_email.strip().lower(),
        "username": username.strip().lower(),
        "platform": platform,
        "product_id": product_id,
        "title": title,
        "url": url,
        "currency_symbol": currency_symbol or "₹",
        "selling_price": round(float(selling_price), 2),
        "mrp": round(float(max(mrp, selling_price)), 2),
        "verdict": verdict,
        "competitor_platform": competitor_platform,
        "competitor_price": round(float(competitor_price), 2) if competitor_price is not None else None,
        "last_viewed_at": datetime.utcnow(),
    }
