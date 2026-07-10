from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from app.core.config import settings
from app.core.database import get_collection
from app.services.payment_service import now_utc

TOKEN_COLLECTION = "doku_snap_access_tokens"


def _token_hash(token: str) -> str:
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


async def issue_inbound_snap_token(*, doku_client_key: str) -> dict[str, Any]:
    token = secrets.token_urlsafe(64)
    ttl = max(60, int(settings.DOKU_SNAP_TOKEN_TTL_SECONDS or 900))
    issued_at = now_utc()
    expires_at = issued_at + timedelta(seconds=ttl)
    await get_collection(TOKEN_COLLECTION).insert_one(
        {
            "token_hash": _token_hash(token),
            "doku_client_key": str(doku_client_key or "").strip(),
            "issued_at": issued_at,
            "expires_at": expires_at,
            "revoked_at": None,
        }
    )
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": ttl,
        "expires_at": expires_at,
    }


async def validate_inbound_snap_token(*, token: str, partner_id: str) -> bool:
    raw_token = str(token or "").strip()
    raw_partner_id = str(partner_id or "").strip()
    if not raw_token or not raw_partner_id:
        return False
    document = await get_collection(TOKEN_COLLECTION).find_one(
        {
            "token_hash": _token_hash(raw_token),
            "doku_client_key": raw_partner_id,
            "expires_at": {"$gt": now_utc()},
            "revoked_at": None,
        },
        {"_id": 1},
    )
    return bool(document)
