import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.services.doku.signatures import (
    build_non_snap_signature,
    build_snap_signature,
    compact_json_bytes,
    verify_non_snap_signature,
    verify_snap_signature,
    verify_snap_token_signature,
)


def test_non_snap_signature_round_trip():
    body = compact_json_bytes({"order": {"amount": 10000}})
    signature = build_non_snap_signature(
        client_id="CLIENT",
        request_id="request-1",
        request_timestamp="2026-07-10T01:00:00Z",
        request_target="/checkout/v1/payment",
        secret_key="secret",
        raw_body=body,
    )
    assert signature.startswith("HMACSHA256=")
    assert verify_non_snap_signature(
        received_signature=signature,
        client_id="CLIENT",
        request_id="request-1",
        request_timestamp="2026-07-10T01:00:00Z",
        request_target="/checkout/v1/payment",
        secret_key="secret",
        raw_body=body,
    )


def test_snap_signature_round_trip():
    body = compact_json_bytes({"partnerReferenceNo": "BDW001"})
    signature = build_snap_signature(
        http_method="POST",
        endpoint_path="/snap-adapter/b2b/v1.0/qr/qr-mpm-generate",
        access_token="token",
        request_timestamp="2026-07-10T09:00:00+08:00",
        client_secret="secret",
        raw_body=body,
    )
    assert verify_snap_signature(
        received_signature=signature,
        http_method="POST",
        endpoint_path="/snap-adapter/b2b/v1.0/qr/qr-mpm-generate",
        access_token="token",
        request_timestamp="2026-07-10T09:00:00+08:00",
        client_secret="secret",
        raw_body=body,
    )


def test_inbound_snap_token_signature_verification():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    client_id = "DOKU-PARTNER"
    timestamp = "2026-07-10T01:00:00Z"
    signature = base64.b64encode(
        private_key.sign(
            f"{client_id}|{timestamp}".encode("utf-8"),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
    ).decode("ascii")

    assert verify_snap_token_signature(
        received_signature=signature,
        client_id=client_id,
        request_timestamp=timestamp,
        doku_public_key_inline=public_pem,
    )
    assert not verify_snap_token_signature(
        received_signature=signature,
        client_id="WRONG",
        request_timestamp=timestamp,
        doku_public_key_inline=public_pem,
    )
