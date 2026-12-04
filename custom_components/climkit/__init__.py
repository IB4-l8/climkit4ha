"""Climkit integration for Home Assistant (Local Gateway & Cloud API)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
from typing import Any, TypeAlias

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CLOUD_API_BASE,
    CONF_CONNECTION_MODE,
    CONF_ENDPOINT_TEMPLATE,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SELECTED_METERS,
    CONF_SITE_ID,
    CONF_USERNAME,
    DEFAULT_CLOUD_SCAN_INTERVAL,
    DEFAULT_ENDPOINT_TEMPLATE,
    DEFAULT_LOCAL_SCAN_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    MODE_CLOUD,
    MODE_LOCAL,
    build_local_meter_url,
)

_LOGGER = logging.getLogger(__name__)
PLATFORMS: list[Platform] = [Platform.SENSOR]

ClimkitCoordinator: TypeAlias = "ClimkitLocalCoordinator | ClimkitCloudCoordinator"
ClimkitConfigEntry: TypeAlias = ConfigEntry[ClimkitCoordinator]


class ClimkitLocalCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Coordinator polling selected meters from a local Climkit gateway."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        host: str,
        port: int,
        endpoint_template: str,
        selected_meters: list[str],
        scan_interval: int,
    ) -> None:
        """Initialize the local Climkit coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"Climkit Local {host}:{port}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.host = host
        self.port = port
        self.endpoint_template = endpoint_template
        self.selected_meters = list(selected_meters)
        self._session = async_get_clientsession(hass)

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        """Fetch latest readings for selected local meters via GET."""
        semaphore = asyncio.Semaphore(5)

        async def _fetch_meter(meter_key: str) -> tuple[str, dict[str, Any]]:
            if ":" not in meter_key:
                raise UpdateFailed(f"Invalid local meter identifier: {meter_key}")
            meter_type, meter_ad = meter_key.split(":", 1)
            url = build_local_meter_url(
                self.host,
                self.port,
                self.endpoint_template,
                meter_type,
                meter_ad,
            )

            async with semaphore:
                try:
                    async with asyncio.timeout(10):
                        async with self._session.get(url) as resp:
                            if resp.status != 200:
                                raise UpdateFailed(
                                    f"Climkit gateway returned HTTP {resp.status} for {meter_key}"
                                )
                            payload = await resp.json(content_type=None)
                except UpdateFailed:
                    raise
                except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                    raise UpdateFailed(
                        f"Error communicating with Climkit gateway for {meter_key}: {err}"
                    ) from err

            if not isinstance(payload, dict):
                raise UpdateFailed(
                    f"Unexpected JSON payload from Climkit gateway for {meter_key}"
                )
            return meter_key, payload

        results = await asyncio.gather(
            *(_fetch_meter(meter_key) for meter_key in self.selected_meters)
        )
        return dict(results)


class ClimkitCloudCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator polling site and meter data from the Climkit Cloud API."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        username: str,
        password: str,
        site_id: str,
        scan_interval: int,
    ) -> None:
        """Initialize the cloud Climkit coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"Climkit Cloud {site_id}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.username = username
        self.password = password
        self.site_id = site_id
        self._session = async_get_clientsession(hass)

    async def _async_update_data(self) -> dict[str, Any]:
        """Authenticate and fetch site and meter data from the Climkit Cloud API."""
        try:
            async with asyncio.timeout(15):
                auth_url = f"{CLOUD_API_BASE}/auth"
                async with self._session.post(
                    auth_url,
                    json={"username": self.username, "password": self.password},
                ) as auth_resp:
                    if auth_resp.status in (401, 403):
                        raise ConfigEntryAuthFailed(
                            "Invalid Climkit Cloud credentials"
                        )
                    if auth_resp.status != 200:
                        raise UpdateFailed(
                            f"Climkit Cloud auth failed with HTTP {auth_resp.status}"
                        )
                    auth_data = await auth_resp.json(content_type=None)

                token = (
                    auth_data.get("access_token")
                    if isinstance(auth_data, dict)
                    else None
                )
                if not token:
                    raise ConfigEntryAuthFailed(
                        "Climkit Cloud auth response missing access_token"
                    )

                headers = {
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                }

                site_url = f"{CLOUD_API_BASE}/installation_infos/{self.site_id}"
                async with self._session.get(site_url, headers=headers) as site_resp:
                    if site_resp.status in (401, 403):
                        raise ConfigEntryAuthFailed(
                            "Unauthorized access to Climkit Cloud site info"
                        )
                    if site_resp.status != 200:
                        raise UpdateFailed(
                            f"Climkit Cloud site info returned HTTP {site_resp.status}"
                        )
                    site_info = await site_resp.json(content_type=None)

                meters_url = f"{CLOUD_API_BASE}/meter_info/{self.site_id}"
                async with self._session.get(meters_url, headers=headers) as meters_resp:
                    if meters_resp.status in (401, 403):
                        raise ConfigEntryAuthFailed(
                            "Unauthorized access to Climkit Cloud meter info"
                        )
                    if meters_resp.status != 200:
                        raise UpdateFailed(
                            f"Climkit Cloud meter info returned HTTP {meters_resp.status}"
                        )
                    meters_data = await meters_resp.json(content_type=None)

                return {
                    "site": site_info if isinstance(site_info, dict) else {},
                    "meters": meters_data if isinstance(meters_data, list) else [],
                }
        except (ConfigEntryAuthFailed, UpdateFailed):
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise UpdateFailed(f"Climkit Cloud API error: {err}") from err


async def async_setup_entry(hass: HomeAssistant, entry: ClimkitConfigEntry) -> bool:
    """Set up Climkit from a config entry."""
    mode = entry.data.get(CONF_CONNECTION_MODE, MODE_CLOUD)

    if mode == MODE_LOCAL:
        host = entry.data[CONF_HOST]
        port = int(entry.data.get(CONF_PORT, DEFAULT_PORT))
        endpoint_template = entry.data.get(
            CONF_ENDPOINT_TEMPLATE, DEFAULT_ENDPOINT_TEMPLATE
        )
        selected_meters = list(entry.data.get(CONF_SELECTED_METERS, []))
        scan_interval = int(
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_LOCAL_SCAN_INTERVAL)
        )
        coordinator: ClimkitCoordinator = ClimkitLocalCoordinator(
            hass=hass,
            entry=entry,
            host=host,
            port=port,
            endpoint_template=endpoint_template,
            selected_meters=selected_meters,
            scan_interval=scan_interval,
        )
    else:
        username = entry.data[CONF_USERNAME]
        password = entry.data[CONF_PASSWORD]
        site_id = entry.data[CONF_SITE_ID]
        scan_interval = int(
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_CLOUD_SCAN_INTERVAL)
        )
        coordinator = ClimkitCloudCoordinator(
            hass=hass,
            entry=entry,
            username=username,
            password=password,
            site_id=site_id,
            scan_interval=scan_interval,
        )

    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    if mode == MODE_LOCAL:
        device_registry = dr.async_get(hass)
        device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, f"local_gateway_{host}_{port}")},
            name=f"Climkit Gateway ({host}:{port})",
            manufacturer="Climkit",
            model="Local Gateway",
        )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ClimkitConfigEntry) -> bool:
    """Unload a Climkit config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
