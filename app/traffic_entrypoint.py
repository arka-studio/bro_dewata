"""Production entrypoint that adds traffic observability to the existing app."""

from app.main import app
from app.core.airport_transfer_sitemap import install_airport_transfer_sitemap
from app.core.traffic_logging import install_traffic_logging


install_airport_transfer_sitemap(app)
install_traffic_logging(app)
