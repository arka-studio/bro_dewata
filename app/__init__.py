# app package
import fastapi.templating

_original_init = fastapi.templating.Jinja2Templates.__init__

def _custom_init(self, *args, **kwargs):
    _original_init(self, *args, **kwargs)
    
    def format_rupiah(value):
        if value is None or value == "":
            return "-"
        try:
            val = float(value)
            formatted = f"{val:,.0f}".replace(",", ".")
            return f"Rp {formatted}"
        except (ValueError, TypeError):
            return str(value)

    def format_currency(value, currency="IDR"):
        if value is None or value == "":
            return "-"
        try:
            val = float(value)
            if str(currency).strip().upper() == "IDR":
                formatted = f"{val:,.0f}".replace(",", ".")
                return f"Rp {formatted}"
            else:
                formatted = f"{val:,.0f}"
                return f"{currency} {formatted}"
        except (ValueError, TypeError):
            return str(value)

    self.env.filters["format_rupiah"] = format_rupiah
    self.env.filters["format_currency"] = format_currency

fastapi.templating.Jinja2Templates.__init__ = _custom_init

