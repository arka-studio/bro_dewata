import fastapi.templating
# Import app to trigger monkeypatch
import app

templates = fastapi.templating.Jinja2Templates(directory="app/templates")

format_rupiah = templates.env.filters["format_rupiah"]
format_currency = templates.env.filters["format_currency"]

print("TESTING format_rupiah:")
print(f"500000 -> {format_rupiah(500000)}")
print(f"1400000.0 -> {format_rupiah(1400000.0)}")
print(f"None -> {format_rupiah(None)}")
print(f"'' -> {format_rupiah('')}")
print(f"'abc' -> {format_rupiah('abc')}")

print("\nTESTING format_currency:")
print(f"500000, IDR -> {format_currency(500000, 'IDR')}")
print(f"100.5, USD -> {format_currency(100.5, 'USD')}")
print(f"None, USD -> {format_currency(None, 'USD')}")
