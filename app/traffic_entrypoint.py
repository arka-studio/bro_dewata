"""Production entrypoint that adds traffic observability to the existing app."""

from app.main import app
from app.core.traffic_logging import install_traffic_logging


install_traffic_logging(app)
