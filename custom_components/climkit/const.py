"""Constants and pure URL helpers for the Climkit integration."""

from __future__ import annotations

DOMAIN = "climkit"

# Connection mode
CONF_CONNECTION_MODE = "connection_mode"
MODE_LOCAL = "local"
MODE_CLOUD = "cloud"

# Local gateway configuration
CONF_HOST = "host"
CONF_PORT = "port"
DEFAULT_PORT = 8080
CONF_ENDPOINT_TEMPLATE = "endpoint_template"
DEFAULT_ENDPOINT_TEMPLATE = "/api/v1/meter/{meter_type}/{meter_ad}/"
CONF_ADDR_START = "addr_start"
DEFAULT_ADDR_START = 1
CONF_ADDR_END = "addr_end"
DEFAULT_ADDR_END = 25
DEFAULT_LOCAL_SCAN_INTERVAL = 60
MIN_LOCAL_SCAN_INTERVAL = 10
METER_TYPES: tuple[str, ...] = ("electricity", "heating", "hot_water", "cold_water")

# Cloud API configuration
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SITE_ID = "site_id"
DEFAULT_CLOUD_SCAN_INTERVAL = 900
MIN_CLOUD_SCAN_INTERVAL = 60
CLOUD_API_BASE = "https://api.climkit.io/v1"

# Common configuration
CONF_SCAN_INTERVAL = "scan_interval"
MAX_SCAN_INTERVAL = 3600
CONF_SELECTED_METERS = "selected_meters"


def normalize_host(host: str) -> str:
    """Normalize a gateway host or IP by stripping scheme and trailing slashes."""
    cleaned = host.strip()
    if cleaned.startswith("http://"):
        cleaned = cleaned[len("http://") :]
    elif cleaned.startswith("https://"):
        cleaned = cleaned[len("https://") :]
    return cleaned.strip("/")


def build_local_meter_url(
    host: str,
    port: int,
    endpoint_template: str,
    meter_type: str,
    meter_ad: int | str,
) -> str:
    """Build the local HTTP GET URL for a Climkit gateway meter."""
    normalized_host = normalize_host(host)
    path = endpoint_template.strip().format(meter_type=meter_type, meter_ad=meter_ad)
    if not path.startswith("/"):
        path = f"/{path}"
    return f"http://{normalized_host}:{port}{path}"
