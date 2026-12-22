"""API clients and discovery helpers for Climkit (Cloud & Local Gateway)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
import time
from typing import Any

import aiohttp

from .const import (
    CLOUD_API_BASE,
    CLOUD_MIN_REQUEST_INTERVAL,
    CLOUD_TOKEN_DEFAULT_TTL,
    DEFAULT_ENDPOINT_TEMPLATE,
    INSTANTANEOUS_ENDPOINT_TEMPLATE,
    LOCAL_MEASUREMENT_KEYS,
    METER_TYPES,
    build_local_meter_url,
    extract_climkit_id,
    template_uses_meter_type,
)


class ClimkitApiError(Exception):
    """Base exception for Climkit API errors."""


class ClimkitAuthError(ClimkitApiError):
    """Raised when authentication or authorization fails."""


class ClimkitCannotConnectError(ClimkitApiError):
    """Raised when the API cannot be reached or returns an unexpected error."""


class ClimkitSiteNotFoundError(ClimkitApiError):
    """Raised when the requested Climkit site cannot be found."""


class ClimkitRateLimitError(ClimkitApiError):
    """Raised when the Climkit API rate limit (HTTP 429) is exceeded."""


def _to_float(value: Any) -> float | None:
    """Safely convert a numeric API value to float."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_token_ttl(auth_data: Mapping[str, Any]) -> float:
    """Parse JWT expiration from Climkit /auth response into a TTL in seconds."""
    valid_until = auth_data.get("valid_until")
    if isinstance(valid_until, Mapping) and "$date" in valid_until:
        valid_until = valid_until["$date"]

    if isinstance(valid_until, (int, float)) and not isinstance(valid_until, bool):
        raw_epoch = float(valid_until)
        epoch_seconds = raw_epoch / 1000.0 if raw_epoch > 1e11 else raw_epoch
        ttl = epoch_seconds - time.time() - 60.0
        return min(max(ttl, 60.0), 900.0)

    if isinstance(valid_until, str):
        try:
            iso_str = valid_until.strip()
            if iso_str.endswith("Z"):
                iso_str = f"{iso_str[:-1]}+00:00"
            expires_at = datetime.fromisoformat(iso_str)
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            ttl = (expires_at - datetime.now(UTC)).total_seconds() - 60.0
            return min(max(ttl, 60.0), 900.0)
        except ValueError:
            pass

    return float(CLOUD_TOKEN_DEFAULT_TTL)


def _extract_last_dict(payload: Any) -> dict[str, Any] | None:
    """Return the most recent dict entry from a list or dict API response."""
    if isinstance(payload, list):
        for item in reversed(payload):
            if isinstance(item, dict):
                return item
        return None
    if isinstance(payload, dict):
        return payload
    return None


def _extract_raw_meter_value(
    entry: Mapping[str, Any], meter_type: str, mode: str
) -> float | None:
    """Extract the appropriate index value from a /meter_data_raw record."""
    if meter_type == "electricity":
        if mode in ("production", "introduction") and entry.get("en_im") is None:
            keys = ("en_ex", "en_im")
        else:
            keys = ("en_im", "en_ex")
        for key in keys:
            value = _to_float(entry.get(key))
            if value is not None:
                return value
        return None

    if meter_type in ("heating", "cooling"):
        return _to_float(entry.get("heat_energy_kwh"))

    if meter_type in ("hot_water", "cold_water"):
        return _to_float(entry.get("vol_m3"))

    return None


def is_valid_local_meter_payload(meter_type: str, payload: Any) -> list[str] | None:
    """Validate a local gateway JSON payload and return recognized numeric keys."""
    if not isinstance(payload, dict) or not payload:
        return None
    if payload.get("valid") is False:
        return None

    allowed_keys = LOCAL_MEASUREMENT_KEYS.get(meter_type, ())
    matched_keys = [
        key
        for key in allowed_keys
        if key in payload and _to_float(payload[key]) is not None
    ]
    if not matched_keys:
        return None
    return sorted(matched_keys)


async def discover_local_meters(
    session: aiohttp.ClientSession,
    host: str,
    port: int,
    endpoint_template: str,
    addr_start: int,
    addr_end: int,
) -> tuple[list[tuple[str, int, list[str]]], str]:
    """Discover reachable local meters using bounded concurrent GET requests.

    Returns (discovered_meters, effective_endpoint_template).
    """
    types_to_probe = (
        METER_TYPES if template_uses_meter_type(endpoint_template) else ("electricity",)
    )

    async def _scan(
        template: str, meter_types: tuple[str, ...]
    ) -> tuple[list[tuple[str, int, list[str]]], bool]:
        targets = [
            (meter_type, address)
            for meter_type in meter_types
            for address in range(addr_start, addr_end + 1)
        ]
        if not targets:
            return [], False

        discovered: list[tuple[str, int, list[str]]] = []

        # Probe the first target before fanning out to fail fast if unreachable.
        first_type, first_addr = targets[0]
        first_url = build_local_meter_url(
            host, port, template, first_type, first_addr
        )
        try:
            async with asyncio.timeout(5):
                async with session.get(first_url) as resp:
                    if resp.status == 200:
                        payload = await resp.json(content_type=None)
                        keys = is_valid_local_meter_payload(first_type, payload)
                        if keys is not None:
                            discovered.append((first_type, first_addr, keys))
        except (aiohttp.ClientConnectorError, TimeoutError):
            return [], False
        except (aiohttp.ClientError, ValueError):
            pass

        if len(targets) > 1:
            semaphore = asyncio.Semaphore(8)

            async def _probe(
                meter_type: str, address: int
            ) -> tuple[str, int, list[str]] | None:
                url = build_local_meter_url(host, port, template, meter_type, address)
                async with semaphore:
                    try:
                        async with asyncio.timeout(5):
                            async with session.get(url) as resp:
                                if resp.status != 200:
                                    return None
                                payload = await resp.json(content_type=None)
                    except (aiohttp.ClientError, TimeoutError, ValueError):
                        return None

                keys = is_valid_local_meter_payload(meter_type, payload)
                if keys is not None:
                    return (meter_type, address, keys)
                return None

            results = await asyncio.gather(
                *(_probe(mt, addr) for mt, addr in targets[1:])
            )
            discovered.extend(item for item in results if item is not None)

        discovered.sort(key=lambda item: (METER_TYPES.index(item[0]), item[1]))
        return discovered, True

    discovered, host_reachable = await _scan(endpoint_template, types_to_probe)
    if (
        host_reachable
        and not discovered
        and endpoint_template.strip() == DEFAULT_ENDPOINT_TEMPLATE
    ):
        fallback_discovered, _ = await _scan(
            INSTANTANEOUS_ENDPOINT_TEMPLATE, ("electricity",)
        )
        if fallback_discovered:
            return fallback_discovered, INSTANTANEOUS_ENDPOINT_TEMPLATE

    return discovered, endpoint_template


class ClimkitCloudClient:
    """Async client for the official Climkit Cloud Developer API (/api/v1)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        api_base: str = CLOUD_API_BASE,
    ) -> None:
        """Initialize the Climkit Cloud API client."""
        self._session = session
        self.username = username
        self.password = password
        self.api_base = api_base.rstrip("/")
        self._token: str | None = None
        self._token_expires_monotonic = 0.0
        self._last_request_monotonic = 0.0
        self._rate_lock = asyncio.Lock()

    async def _throttle(self) -> None:
        """Enforce the Climkit Cloud API 1 request/second rate limit."""
        async with self._rate_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_monotonic
            if self._last_request_monotonic > 0 and elapsed < CLOUD_MIN_REQUEST_INTERVAL:
                await asyncio.sleep(CLOUD_MIN_REQUEST_INTERVAL - elapsed)
            self._last_request_monotonic = time.monotonic()

    async def async_get_token(self, force_refresh: bool = False) -> str:
        """Authenticate against POST /auth and cache the returned JWT token."""
        if (
            not force_refresh
            and self._token is not None
            and time.monotonic() < self._token_expires_monotonic
        ):
            return self._token

        auth_url = f"{self.api_base}/auth"
        for attempt in range(2):
            await self._throttle()
            try:
                async with asyncio.timeout(15):
                    async with self._session.post(
                        auth_url,
                        json={"username": self.username, "password": self.password},
                    ) as resp:
                        if resp.status == 429:
                            if attempt == 0:
                                await asyncio.sleep(1.5)
                                continue
                            raise ClimkitRateLimitError(
                                "Climkit Cloud API rate limit exceeded during auth"
                            )
                        if resp.status in (401, 403):
                            raise ClimkitAuthError("Invalid Climkit Cloud credentials")
                        if resp.status != 200:
                            raise ClimkitCannotConnectError(
                                f"Climkit Cloud auth failed with HTTP {resp.status}"
                            )
                        auth_data = await resp.json(content_type=None)
            except ClimkitApiError:
                raise
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise ClimkitCannotConnectError(
                    f"Error authenticating with Climkit Cloud API: {err}"
                ) from err

            token = (
                auth_data.get("access_token") if isinstance(auth_data, Mapping) else None
            )
            if not isinstance(token, str) or not token.strip():
                raise ClimkitAuthError(
                    "Climkit Cloud auth response missing access_token"
                )

            self._token = token.strip()
            self._token_expires_monotonic = time.monotonic() + _parse_token_ttl(
                auth_data
            )
            return self._token

        raise ClimkitRateLimitError("Climkit Cloud API rate limit exceeded during auth")

    async def _async_request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        allow_404: bool = False,
    ) -> Any:
        """Send an authenticated, rate-limited request to the Climkit Cloud API."""
        normalized_path = path if path.startswith("/") else f"/{path}"
        url = f"{self.api_base}{normalized_path}"
        force_refresh = False
        auth_retried = False
        rate_retried = False

        while True:
            token = await self.async_get_token(force_refresh=force_refresh)
            force_refresh = False
            await self._throttle()

            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            should_retry_auth = False
            should_retry_rate = False

            try:
                async with asyncio.timeout(15):
                    async with self._session.request(
                        method,
                        url,
                        headers=headers,
                        json=json_body,
                    ) as resp:
                        if resp.status == 401:
                            if not auth_retried:
                                auth_retried = True
                                force_refresh = True
                                should_retry_auth = True
                            else:
                                raise ClimkitAuthError(
                                    "Unauthorized access to Climkit Cloud API"
                                )
                        elif resp.status == 403:
                            raise ClimkitAuthError(
                                "Access denied by Climkit Cloud API"
                            )
                        elif resp.status == 429:
                            if not rate_retried:
                                rate_retried = True
                                should_retry_rate = True
                            else:
                                raise ClimkitRateLimitError(
                                    f"Climkit Cloud API rate limit exceeded for {normalized_path}"
                                )
                        elif resp.status == 404 or (allow_404 and resp.status == 400):
                            if allow_404:
                                return None
                            raise ClimkitSiteNotFoundError(
                                f"Climkit resource not found: {normalized_path}"
                            )
                        elif resp.status != 200:
                            raise ClimkitCannotConnectError(
                                f"Climkit Cloud API returned HTTP {resp.status} for {normalized_path}"
                            )
                        else:
                            return await resp.json(content_type=None)
            except ClimkitApiError:
                raise
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise ClimkitCannotConnectError(
                    f"Climkit Cloud API error for {normalized_path}: {err}"
                ) from err

            if should_retry_auth:
                continue
            if should_retry_rate:
                await asyncio.sleep(1.5)
                continue

    async def async_get_installations(self) -> list[dict[str, Any]]:
        """Retrieve all authorized sites via GET /all_installations."""
        data = await self._async_request("GET", "/all_installations")
        if not isinstance(data, list):
            raise ClimkitCannotConnectError(
                "Unexpected response from Climkit /all_installations"
            )

        normalized: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            entry = dict(item)
            site_id = extract_climkit_id(item, "id", "_id", "site_id", "site_ref")
            if site_id is not None:
                entry["id"] = site_id
            normalized.append(entry)
        return normalized

    async def async_get_site_info(self, site_id: str) -> dict[str, Any]:
        """Retrieve metadata for a site via GET /installation_infos/<site_id>."""
        data = await self._async_request(
            "GET", f"/installation_infos/{site_id}", allow_404=True
        )
        return data if isinstance(data, dict) else {}

    async def async_get_meters(self, site_id: str) -> list[dict[str, Any]]:
        """Retrieve meters for a site via GET /meter_info/<site_id>."""
        data = await self._async_request("GET", f"/meter_info/{site_id}")
        if not isinstance(data, list):
            raise ClimkitCannotConnectError(
                f"Unexpected response from Climkit /meter_info/{site_id}"
            )

        normalized: list[dict[str, Any]] = []
        for meter in data:
            if not isinstance(meter, dict):
                continue
            entry = dict(meter)
            meter_id = extract_climkit_id(meter, "id", "_id", "meter_id")
            if meter_id is not None:
                entry["id"] = meter_id
            normalized.append(entry)
        return normalized

    async def async_resolve_site_and_meters(
        self, site_input: str
    ) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
        """Resolve a site ID, site_ref, or name and return (site_id, site_info, meters)."""
        candidate = site_input.strip()
        try:
            meters = await self.async_get_meters(candidate)
        except ClimkitSiteNotFoundError:
            installations = await self.async_get_installations()
            needle = candidate.lower()
            matched_site: dict[str, Any] | None = None
            for item in installations:
                candidates = {
                    str(item.get("site_ref") or "").strip().lower(),
                    str(item.get("id") or "").strip().lower(),
                    (extract_climkit_id(item, "_id") or "").lower(),
                    str(item.get("name") or "").strip().lower(),
                }
                if needle in candidates:
                    matched_site = item
                    break

            if matched_site is None:
                raise

            resolved_id = extract_climkit_id(
                matched_site, "id", "_id", "site_id", "site_ref"
            )
            if not resolved_id or resolved_id == candidate:
                raise

            meters = await self.async_get_meters(resolved_id)
            return resolved_id, matched_site, meters

        site_info = await self.async_get_site_info(candidate)
        return candidate, site_info, meters

    async def async_fetch_site_snapshot(
        self,
        site_id: str,
        selected_meters: list[str],
        cached_site_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Fetch site metadata, validated site metrics, and selected meter readings."""
        site_info = (
            dict(cached_site_info)
            if cached_site_info
            else await self.async_get_site_info(site_id)
        )
        meters = await self.async_get_meters(site_id)

        now_utc = datetime.now(UTC).replace(tzinfo=None)
        year_start = datetime(now_utc.year, 1, 1)
        raw_start = now_utc - timedelta(days=7)
        now_iso = now_utc.isoformat(timespec="seconds")
        year_start_iso = year_start.isoformat(timespec="seconds")
        raw_start_iso = raw_start.isoformat(timespec="seconds")

        site_metrics: dict[str, Any] = {}
        try:
            raw_site_data = await self._async_request(
                "POST",
                f"/site_data/{site_id}/electricity",
                json_body={
                    "t_s": year_start_iso,
                    "t_e": now_iso,
                    "sampling_frequency": "Y",
                },
                allow_404=True,
            )
        except ClimkitCannotConnectError:
            raw_site_data = None

        last_site_entry = _extract_last_dict(raw_site_data)
        if last_site_entry is not None:
            site_metrics = last_site_entry

        selected_set = {str(meter_id) for meter_id in selected_meters}
        meter_readings: dict[str, float] = {}

        for meter in meters:
            meter_id = extract_climkit_id(meter, "id", "_id", "meter_id")
            if meter_id is None or meter_id not in selected_set:
                continue

            is_rule_meter = (
                bool(meter.get("is_rule_meter", False))
                or meter.get("is_physical") is False
            )
            meter_type = str(meter.get("type", "electricity"))
            mode = str(meter.get("mode", ""))
            value: float | None = None

            if not is_rule_meter:
                try:
                    raw_payload = await self._async_request(
                        "POST",
                        f"/meter_data_raw/{site_id}/{meter_id}",
                        json_body={"t_s": raw_start_iso, "t_e": now_iso},
                        allow_404=True,
                    )
                except ClimkitCannotConnectError:
                    raw_payload = None

                if raw_payload == []:
                    try:
                        raw_payload = await self._async_request(
                            "POST",
                            f"/meter_data_raw/{site_id}/{meter_id}",
                            json_body={},
                            allow_404=True,
                        )
                    except ClimkitCannotConnectError:
                        raw_payload = None

                last_raw = _extract_last_dict(raw_payload)
                if last_raw is not None:
                    value = _extract_raw_meter_value(last_raw, meter_type, mode)

            if value is None:
                try:
                    validated_payload = await self._async_request(
                        "POST",
                        f"/meter_data/{site_id}/{meter_id}",
                        json_body={
                            "t_s": year_start_iso,
                            "t_e": now_iso,
                            "sampling_frequency": "Y",
                        },
                        allow_404=True,
                    )
                except ClimkitCannotConnectError:
                    validated_payload = None

                last_validated = _extract_last_dict(validated_payload)
                if last_validated is not None:
                    value = _to_float(last_validated.get("total"))

            if value is None:
                value = _to_float(meter.get("last_value"))
            if value is None:
                value = _to_float(meter.get("reading"))

            if value is not None:
                meter_readings[meter_id] = value
                meter["last_value"] = value

        return {
            "site": site_info,
            "site_data": site_metrics,
            "meters": meters,
            "meter_readings": meter_readings,
        }
