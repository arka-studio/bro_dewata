from __future__ import annotations

from app.routes import payment_routes

for group in payment_routes.PAYMENT_METHOD_GROUPS:
    if group.get("id") == "card":
        group["label"] = "Credit/Debit Card"
        group["description"] = "Pay securely by card."
    elif group.get("id") == "virtual_account":
        group["label"] = "Virtual Account"
        group["description"] = "Pay from mobile banking, internet banking, or ATM transfer."
    elif group.get("id") == "ewallet":
        group["label"] = "E-Wallet & QRIS"
        group["description"] = "Pay with e-wallets or QRIS-supported apps."

payment_routes.PAYMENT_METHODS = {
    method["id"]: method
    for group in payment_routes.PAYMENT_METHOD_GROUPS
    for method in group["methods"]
}
