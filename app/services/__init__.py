# app/services package

# Import small runtime patches used by existing service modules.
# This keeps the airport transfer stop carousel stable after a stop is added.
try:
    from app.services import airport_transfer_stop_state_patch  # noqa: F401
except Exception:
    pass
