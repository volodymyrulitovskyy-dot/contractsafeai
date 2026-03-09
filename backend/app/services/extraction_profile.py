"""Extraction profile defaults and persistence helpers."""

import copy
import json
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.extraction_profile import ExtractionProfile

VALID_FIELD_TYPES = {"string", "long_text", "number", "date", "boolean"}
TABLE_CAPTURE_KEYS = (
    "billing_milestones",
    "revenue_milestones",
    "deliverables",
    "obligations",
)

DEFAULT_EXTRACTION_PROFILE = {
    "fields": [
        {
            "key": "customer_name",
            "label": "Customer Name",
            "type": "string",
            "enabled": True,
            "description": "Legal name of the customer/buyer.",
            "source": "standard",
        },
        {
            "key": "contract_name",
            "label": "Contract Name",
            "type": "string",
            "enabled": True,
            "description": "Contract title or agreement name.",
            "source": "standard",
        },
        {
            "key": "effective_date",
            "label": "Start Date",
            "type": "date",
            "enabled": True,
            "description": "Effective/start date of the agreement.",
            "source": "standard",
        },
        {
            "key": "expiration_date",
            "label": "End Date",
            "type": "date",
            "enabled": True,
            "description": "Expiration/end/termination date.",
            "source": "standard",
        },
        {
            "key": "total_value",
            "label": "Contract Value",
            "type": "number",
            "enabled": True,
            "description": "Total contract value/consideration.",
            "source": "standard",
        },
        {
            "key": "payment_terms",
            "label": "Payment Terms",
            "type": "long_text",
            "enabled": True,
            "description": "Payment cadence and term details.",
            "source": "standard",
        },
        {
            "key": "liquidated_damages",
            "label": "Liquidated Damages",
            "type": "long_text",
            "enabled": True,
            "description": "Liquidated damages clause details and triggers.",
            "source": "standard",
        },
        {
            "key": "key_terms",
            "label": "Key Terms",
            "type": "long_text",
            "enabled": True,
            "description": "Key commercial/legal terms summary.",
            "source": "standard",
        },
    ],
    "tables": {
        "billing_milestones": True,
        "revenue_milestones": True,
        "deliverables": True,
        "obligations": True,
    },
    "capture_notes": "",
}


def get_default_extraction_profile() -> dict:
    return copy.deepcopy(DEFAULT_EXTRACTION_PROFILE)


def _normalize_field_key(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9_]+", "_", (value or "").strip().lower())
    normalized = re.sub(r"_+", "_", normalized).strip("_")
    return normalized[:64]


def _normalize_field_type(value: str) -> str:
    normalized = (value or "string").strip().lower()
    if normalized not in VALID_FIELD_TYPES:
        return "string"
    return normalized


def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return bool(value)


def normalize_extraction_profile(raw_profile: dict | None) -> dict:
    defaults = get_default_extraction_profile()
    default_by_key = {f["key"]: copy.deepcopy(f) for f in defaults["fields"]}
    default_order = [f["key"] for f in defaults["fields"]]

    fields_in = raw_profile.get("fields", []) if isinstance(raw_profile, dict) else []
    custom_fields: list[dict] = []
    seen: set[str] = set()

    # Start from defaults and apply incoming values where provided.
    normalized_defaults: list[dict] = []
    for key in default_order:
        base = default_by_key[key]
        candidate = None
        for item in fields_in:
            if not isinstance(item, dict):
                continue
            if _normalize_field_key(item.get("key", "")) == key:
                candidate = item
                break
        if candidate:
            base["label"] = str(candidate.get("label") or base["label"])[:120]
            base["type"] = _normalize_field_type(candidate.get("type") or base["type"])
            base["enabled"] = _to_bool(candidate.get("enabled", True))
            base["description"] = str(candidate.get("description") or base["description"])[:500]
        normalized_defaults.append(base)
        seen.add(key)

    for item in fields_in:
        if not isinstance(item, dict):
            continue
        key = _normalize_field_key(item.get("key", ""))
        if not key or key in seen:
            continue
        custom_fields.append(
            {
                "key": key,
                "label": str(item.get("label") or key.replace("_", " ").title())[:120],
                "type": _normalize_field_type(item.get("type") or "string"),
                "enabled": _to_bool(item.get("enabled", True)),
                "description": str(item.get("description") or "")[:500],
                "source": "custom",
            }
        )
        seen.add(key)
        if len(custom_fields) >= 40:
            break

    tables_in = raw_profile.get("tables", {}) if isinstance(raw_profile, dict) else {}
    normalized_tables = {}
    for key in TABLE_CAPTURE_KEYS:
        default_value = defaults["tables"].get(key, True)
        if isinstance(tables_in, dict) and key in tables_in:
            normalized_tables[key] = _to_bool(tables_in.get(key))
        else:
            normalized_tables[key] = default_value

    capture_notes = ""
    if isinstance(raw_profile, dict):
        capture_notes = str(raw_profile.get("capture_notes") or "")[:3000]

    return {
        "fields": normalized_defaults + custom_fields,
        "tables": normalized_tables,
        "capture_notes": capture_notes,
    }


def _safe_load_profile_json(raw: str) -> dict:
    try:
        data = json.loads(raw or "{}")
    except Exception:
        data = {}
    return normalize_extraction_profile(data)


async def ensure_extraction_profile_table_async(db: AsyncSession) -> None:
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS extraction_profiles (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL UNIQUE REFERENCES tenants(id),
                profile_json TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
    )


def ensure_extraction_profile_table_sync(db: Session) -> None:
    db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS extraction_profiles (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL UNIQUE REFERENCES tenants(id),
                profile_json TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
    )


async def get_extraction_profile_async(db: AsyncSession, tenant_id: str) -> dict:
    await ensure_extraction_profile_table_async(db)
    result = await db.execute(
        select(ExtractionProfile).where(ExtractionProfile.tenant_id == tenant_id)
    )
    record = result.scalar_one_or_none()
    if not record:
        default_profile = get_default_extraction_profile()
        db.add(
            ExtractionProfile(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                profile_json=json.dumps(default_profile),
            )
        )
        await db.flush()
        return default_profile
    return _safe_load_profile_json(record.profile_json)


async def upsert_extraction_profile_async(
    db: AsyncSession,
    tenant_id: str,
    profile_payload: dict,
) -> dict:
    await ensure_extraction_profile_table_async(db)
    normalized = normalize_extraction_profile(profile_payload)
    serialized = json.dumps(normalized)

    result = await db.execute(
        select(ExtractionProfile).where(ExtractionProfile.tenant_id == tenant_id)
    )
    record = result.scalar_one_or_none()
    if not record:
        record = ExtractionProfile(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            profile_json=serialized,
        )
        db.add(record)
    else:
        record.profile_json = serialized
        record.updated_at = datetime.now(timezone.utc)
    await db.flush()
    return normalized


def get_extraction_profile_sync(db: Session, tenant_id: str) -> dict:
    try:
        ensure_extraction_profile_table_sync(db)
        record = (
            db.query(ExtractionProfile)
            .filter(ExtractionProfile.tenant_id == tenant_id)
            .first()
        )
        if not record:
            default_profile = get_default_extraction_profile()
            db.add(
                ExtractionProfile(
                    id=str(uuid.uuid4()),
                    tenant_id=tenant_id,
                    profile_json=json.dumps(default_profile),
                )
            )
            db.flush()
            return default_profile
        return _safe_load_profile_json(record.profile_json)
    except Exception:
        # Never block extraction if profile persistence has an issue.
        return get_default_extraction_profile()
