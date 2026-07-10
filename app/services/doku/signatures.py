from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

JAKARTA_TZ = timezone(timedelta(hours=7))


def compact_json_bytes(payload: dict[str, Any] | None) -> bytes:
    return json.dumps(payload or {}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def snap_timestamp() -> str:
    return datetime.now(JAKARTA_TZ).replace(microsecond=0).isoformat()


def numeric_external_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f") + f"{secrets.randbelow(1000):03d}"


def non_snap_digest(raw_body: bytes) -> str:
    return base64.b64encode(hashlib.sha256(raw_body).digest()).decode("ascii")


def build_non_snap_signature(
    *,
    client_id: str,
    request_id: str,
    request_timestamp: str,
    request_target: str,
    secret_key: str,
    raw_body: bytes | None = None,
) -> str:
    components = [
        f"Client-Id:{client_id}",
        f"Request-Id:{request_id}",
        f"Request-Timestamp:{request_timestamp}",
        f"Request-Target:{request_target}",
    ]
    if raw_body is not None:
        components.append(f"Digest:{non_snap_digest(raw_body)}")
    raw_signature = "\n".join(components).encode("utf-8")
    encoded = base64.b64encode(
        hmac.new(secret_key.encode("utf-8"), raw_signature, hashlib.sha256).digest()
    ).decode("ascii")
    return f"HMACSHA256={encoded}"


def verify_non_snap_signature(
    *,
    received_signature: str,
    client_id: str,
    request_id: str,
    request_timestamp: str,
    request_target: str,
    secret_key: str,
    raw_body: bytes,
) -> bool:
    expected = build_non_snap_signature(
        client_id=client_id,
        request_id=request_id,
        request_timestamp=request_timestamp,
        request_target=request_target,
        secret_key=secret_key,
        raw_body=raw_body,
    )
    return bool(received_signature) and hmac.compare_digest(received_signature.strip(), expected)


def _read_pem(*, inline_pem: str = "", path: str = "", label: str) -> bytes:
    value = str(inline_pem or "").strip()
    if value:
        return value.replace("\\n", "\n").encode("utf-8")
    file_path = str(path or "").strip()
    if not file_path:
        raise RuntimeError(f"{label} is not configured")
    try:
        return Path(file_path).read_bytes()
    except OSError as exc:
        raise RuntimeError(f"Unable to read {label}: {file_path}") from exc


def _read_private_key(*, inline_pem: str = "", path: str = "") -> bytes:
    return _read_pem(
        inline_pem=inline_pem,
        path=path,
        label="DOKU SNAP merchant private key",
    )


def _read_doku_public_key(*, inline_pem: str = "", path: str = "") -> bytes:
    return _read_pem(
        inline_pem=inline_pem,
        path=path,
        label="DOKU SNAP public key",
    )


def build_snap_token_signature(
    *,
    client_id: str,
    request_timestamp: str,
    private_key_inline: str = "",
    private_key_path: str = "",
) -> str:
    private_key = serialization.load_pem_private_key(
        _read_private_key(inline_pem=private_key_inline, path=private_key_path),
        password=None,
    )
    string_to_sign = f"{client_id}|{request_timestamp}".encode("utf-8")
    signature = private_key.sign(string_to_sign, padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(signature).decode("ascii")


def verify_snap_token_signature(
    *,
    received_signature: str,
    client_id: str,
    request_timestamp: str,
    doku_public_key_inline: str = "",
    doku_public_key_path: str = "",
) -> bool:
    if not received_signature:
        return False
    public_key = serialization.load_pem_public_key(
        _read_doku_public_key(
            inline_pem=doku_public_key_inline,
            path=doku_public_key_path,
        )
    )
    try:
        public_key.verify(
            base64.b64decode(received_signature),
            f"{client_id}|{request_timestamp}".encode("utf-8"),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def build_snap_signature(
    *,
    http_method: str,
    endpoint_path: str,
    access_token: str,
    request_timestamp: str,
    client_secret: str,
    raw_body: bytes,
) -> str:
    body_hash = hashlib.sha256(raw_body).hexdigest().lower()
    string_to_sign = (
        f"{http_method.upper()}:{endpoint_path}:{access_token}:{body_hash}:{request_timestamp}"
    ).encode("utf-8")
    return base64.b64encode(
        hmac.new(client_secret.encode("utf-8"), string_to_sign, hashlib.sha512).digest()
    ).decode("ascii")


def verify_snap_signature(
    *,
    received_signature: str,
    http_method: str,
    endpoint_path: str,
    access_token: str,
    request_timestamp: str,
    client_secret: str,
    raw_body: bytes,
) -> bool:
    expected = build_snap_signature(
        http_method=http_method,
        endpoint_path=endpoint_path,
        access_token=access_token,
        request_timestamp=request_timestamp,
        client_secret=client_secret,
        raw_body=raw_body,
    )
    return bool(received_signature) and hmac.compare_digest(received_signature.strip(), expected)
