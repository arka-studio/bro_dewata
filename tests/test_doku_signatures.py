from app.services.doku.signatures import (
    build_non_snap_signature,
    build_snap_signature,
    compact_json_bytes,
    verify_non_snap_signature,
    verify_snap_signature,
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
