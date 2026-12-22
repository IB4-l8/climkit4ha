"""Constants and pure URL helpers for the Climkit integration."""

from __future__ import annotations

from collections.abc import Mapping
from string import Formatter
from typing import Any
from urllib.parse import urlsplit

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
INSTANTANEOUS_ENDPOINT_TEMPLATE = "/api/v1/meter/{meter_ad}/"
CONF_ADDR_START = "addr_start"
DEFAULT_ADDR_START = 1
CONF_ADDR_END = "addr_end"
DEFAULT_ADDR_END = 25
DEFAULT_LOCAL_SCAN_INTERVAL = 60
MIN_LOCAL_SCAN_INTERVAL = 10
METER_TYPES: tuple[str, ...] = ("electricity", "heating", "hot_water", "cold_water")
LOCAL_MEASUREMENT_KEYS: dict[str, tuple[str, ...]] = {
    "electricity": ("total_W", "en_im", "en_ex", "L1_a", "L2_a", "L3_a"),
    "heating": (
        "heat_energy_kwh",
        "power_kw",
        "flow_temp",
        "diff_temp",
        "vol_flow_m3_h",
    ),
    "hot_water": ("vol_m3",),
    "cold_water": ("vol_m3",),
}

# Cloud API configuration
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SITE_ID = "site_id"
DEFAULT_CLOUD_SCAN_INTERVAL = 900
MIN_CLOUD_SCAN_INTERVAL = 60
CLOUD_API_BASE = "https://api.climkit.io/api/v1"
CLOUD_MIN_REQUEST_INTERVAL = 1.05
CLOUD_TOKEN_DEFAULT_TTL = 840

# Common configuration
CONF_SCAN_INTERVAL = "scan_interval"
MAX_SCAN_INTERVAL = 3600
CONF_SELECTED_METERS = "selected_meters"

_ALLOWED_TEMPLATE_FIELDS = frozenset({"meter_type", "meter_ad", "prim_ad"})


def parse_host_and_port(
    host: str, default_port: int | None = None
) -> tuple[str, int | None]:
    """Parse host/URL input and return (hostname, port)."""
    cleaned = host.strip()
    if not cleaned:
        return "", default_port

    if "://" in cleaned:
        candidate = cleaned
    else:
        authority, sep, rest = cleaned.partition("/")
        if authority.count(":") >= 2 and not authority.startswith("["):
            candidate = f"http://[{authority}]{sep}{rest}"
        else:
            candidate = f"http://{cleaned}"
    parsed = urlsplit(candidate)
    hostname = parsed.hostname or ""

    try:
        port = parsed.port
    except ValueError:
        port = None

    if not hostname:
        netloc = parsed.netloc or cleaned.split("/", 1)[0]
        if netloc.startswith("[") and "]" in netloc:
            hostname = netloc[1 : netloc.index("]")]
        else:
            hostname = netloc.split(":", 1)[0]

    return hostname.strip("/"), port if port is not None else default_port


def normalize_host(host: str) -> str:
    """Normalize a gateway host or IP by stripping scheme, port, and path."""
    hostname, _ = parse_host_and_port(host)
    return hostname


def template_uses_meter_type(endpoint_template: str) -> bool:
    """Return True if the endpoint template includes the {meter_type} placeholder."""
    try:
        parsed = Formatter().parse(endpoint_template.strip())
        return any(field_name == "meter_type" for _, field_name, _, _ in parsed)
    except ValueError:
        return False


def validate_endpoint_template(endpoint_template: str) -> bool:
    """Validate that a local endpoint template uses supported placeholders."""
    cleaned = endpoint_template.strip()
    if not cleaned:
        return False

    try:
        parsed = list(Formatter().parse(cleaned))
    except ValueError:
        return False

    fields: set[str] = set()
    for _, field_name, _, _ in parsed:
        if field_name is None:
            continue
        if field_name not in _ALLOWED_TEMPLATE_FIELDS:
            return False
        fields.add(field_name)

    if "meter_ad" not in fields and "prim_ad" not in fields:
        return False

    try:
        cleaned.format(meter_type=METER_TYPES[0], meter_ad=1, prim_ad=1)
    except (KeyError, ValueError, IndexError):
        return False

    return True


def build_local_meter_url(
    host: str,
    port: int,
    endpoint_template: str,
    meter_type: str,
    meter_ad: int | str,
) -> str:
    """Build the local HTTP GET URL for a Climkit gateway meter."""
    normalized_host = normalize_host(host)
    if ":" in normalized_host and not normalized_host.startswith("["):
        formatted_host = f"[{normalized_host}]"
    else:
        formatted_host = normalized_host

    path = endpoint_template.strip().format(
        meter_type=meter_type,
        meter_ad=meter_ad,
        prim_ad=meter_ad,
    )
    if not path.startswith("/"):
        path = f"/{path}"
    return f"http://{formatted_host}:{port}{path}"


def extract_climkit_id(item: Mapping[str, Any], *keys: str) -> str | None:
    """Extract a string identifier from Climkit JSON (handles MongoDB $oid)."""
    lookup_keys = keys if keys else ("id", "_id")
    for key in lookup_keys:
        value = item.get(key)
        if isinstance(value, Mapping) and "$oid" in value:
            oid = str(value["$oid"]).strip()
            if oid:
                return oid
        elif isinstance(value, (str, int)) and not isinstance(value, bool):
            text = str(value).strip()
            if text:
                return text
    return None
