"""Config flow for the Climkit (Local & Cloud) integration."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CLOUD_API_BASE,
    CONF_ADDR_END,
    CONF_ADDR_START,
    CONF_CONNECTION_MODE,
    CONF_ENDPOINT_TEMPLATE,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SELECTED_METERS,
    CONF_SITE_ID,
    CONF_USERNAME,
    DEFAULT_ADDR_END,
    DEFAULT_ADDR_START,
    DEFAULT_CLOUD_SCAN_INTERVAL,
    DEFAULT_ENDPOINT_TEMPLATE,
    DEFAULT_LOCAL_SCAN_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    METER_TYPES,
    MIN_CLOUD_SCAN_INTERVAL,
    MIN_LOCAL_SCAN_INTERVAL,
    MODE_CLOUD,
    MODE_LOCAL,
    build_local_meter_url,
    normalize_host,
)


class ClimkitConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Climkit."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the Climkit config flow."""
        self._local_config: dict[str, Any] = {}
        self._local_discovered: list[tuple[str, int, list[str]]] = []
        self._cloud_config: dict[str, Any] = {}
        self._cloud_discovered: list[dict[str, Any]] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the connection mode selection menu."""
        return self.async_show_menu(
            step_id="user",
            menu_options=[MODE_LOCAL, MODE_CLOUD],
        )

    async def async_step_local(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle local gateway configuration and read-only meter discovery."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = normalize_host(user_input[CONF_HOST])
            port = int(user_input[CONF_PORT])
            endpoint_template = user_input[CONF_ENDPOINT_TEMPLATE].strip()
            scan_interval = int(user_input[CONF_SCAN_INTERVAL])
            addr_start = int(user_input[CONF_ADDR_START])
            addr_end = int(user_input[CONF_ADDR_END])

            if not host:
                errors["base"] = "cannot_connect"
            elif addr_start > addr_end:
                errors["base"] = "invalid_range"
            else:
                try:
                    build_local_meter_url(
                        host, port, endpoint_template, METER_TYPES[0], addr_start
                    )
                except (KeyError, ValueError, IndexError):
                    errors["base"] = "invalid_endpoint_template"

            if not errors:
                await self.async_set_unique_id(f"climkit_local_{host}_{port}")
                self._abort_if_unique_id_configured()

                discovered = await self._discover_local_meters(
                    host, port, endpoint_template, addr_start, addr_end
                )
                if not discovered:
                    errors["base"] = "cannot_connect"
                else:
                    self._local_config = {
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_ENDPOINT_TEMPLATE: endpoint_template,
                        CONF_SCAN_INTERVAL: scan_interval,
                        CONF_ADDR_START: addr_start,
                        CONF_ADDR_END: addr_end,
                    }
                    self._local_discovered = discovered
                    return await self.async_step_local_meters()

        data_schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=65535)
                ),
                vol.Required(
                    CONF_ENDPOINT_TEMPLATE, default=DEFAULT_ENDPOINT_TEMPLATE
                ): str,
                vol.Required(
                    CONF_SCAN_INTERVAL, default=DEFAULT_LOCAL_SCAN_INTERVAL
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_LOCAL_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
                vol.Required(CONF_ADDR_START, default=DEFAULT_ADDR_START): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=255)
                ),
                vol.Required(CONF_ADDR_END, default=DEFAULT_ADDR_END): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=255)
                ),
            }
        )

        return self.async_show_form(
            step_id="local",
            data_schema=data_schema,
            errors=errors,
        )

    async def async_step_local_meters(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle explicit selection of discovered local meters."""
        errors: dict[str, str] = {}

        if user_input is not None:
            selected = user_input.get(CONF_SELECTED_METERS, [])
            if not selected:
                errors["base"] = "no_meter_selected"
            else:
                host = self._local_config[CONF_HOST]
                port = self._local_config[CONF_PORT]
                return self.async_create_entry(
                    title=f"Climkit Local ({host}:{port})",
                    data={
                        CONF_CONNECTION_MODE: MODE_LOCAL,
                        **self._local_config,
                        CONF_SELECTED_METERS: selected,
                    },
                )

        options = [
            {
                "value": f"{meter_type}:{address}",
                "label": f"{meter_type} #{address} ({', '.join(keys)})",
            }
            for meter_type, address, keys in self._local_discovered
        ]

        meters_schema = vol.Schema(
            {
                vol.Required(CONF_SELECTED_METERS, default=[]): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.LIST,
                        multiple=True,
                    )
                )
            }
        )

        return self.async_show_form(
            step_id="local_meters",
            data_schema=meters_schema,
            errors=errors,
        )

    async def async_step_cloud(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle Climkit Cloud API credentials and site selection."""
        errors: dict[str, str] = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            site_id = user_input[CONF_SITE_ID].strip()
            scan_interval = int(user_input[CONF_SCAN_INTERVAL])

            if not username or not site_id:
                errors["base"] = "invalid_auth"
            else:
                await self.async_set_unique_id(f"climkit_cloud_{site_id}")
                self._abort_if_unique_id_configured()

                meters, error = await self._fetch_cloud_meters(
                    username, password, site_id
                )
                if error is not None or meters is None:
                    errors["base"] = error or "cannot_connect"
                else:
                    self._cloud_config = {
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_SITE_ID: site_id,
                        CONF_SCAN_INTERVAL: scan_interval,
                    }
                    self._cloud_discovered = meters
                    return await self.async_step_cloud_meters()

        data_schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Required(CONF_SITE_ID): str,
                vol.Required(
                    CONF_SCAN_INTERVAL, default=DEFAULT_CLOUD_SCAN_INTERVAL
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_CLOUD_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
            }
        )

        return self.async_show_form(
            step_id="cloud",
            data_schema=data_schema,
            errors=errors,
        )

    async def async_step_cloud_meters(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle explicit selection of cloud meters."""
        errors: dict[str, str] = {}

        if user_input is not None:
            selected = user_input.get(CONF_SELECTED_METERS, [])
            if not selected:
                errors["base"] = "no_meter_selected"
            else:
                site_id = self._cloud_config[CONF_SITE_ID]
                return self.async_create_entry(
                    title=f"Climkit Cloud ({site_id})",
                    data={
                        CONF_CONNECTION_MODE: MODE_CLOUD,
                        **self._cloud_config,
                        CONF_SELECTED_METERS: selected,
                    },
                )

        options = []
        for meter in self._cloud_discovered:
            if not isinstance(meter, dict) or meter.get("id") is None:
                continue
            meter_id = str(meter["id"])
            name = meter.get("name") or f"Compteur {meter_id}"
            meter_type = meter.get("type", "unknown")
            options.append({"value": meter_id, "label": f"{name} ({meter_type})"})

        meters_schema = vol.Schema(
            {
                vol.Required(CONF_SELECTED_METERS, default=[]): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.LIST,
                        multiple=True,
                    )
                )
            }
        )

        return self.async_show_form(
            step_id="cloud_meters",
            data_schema=meters_schema,
            errors=errors,
        )

    async def _discover_local_meters(
        self,
        host: str,
        port: int,
        endpoint_template: str,
        addr_start: int,
        addr_end: int,
    ) -> list[tuple[str, int, list[str]]]:
        """Discover reachable local meters using bounded concurrent GET requests."""
        session = async_get_clientsession(self.hass)
        semaphore = asyncio.Semaphore(5)

        async def _probe(
            meter_type: str, address: int
        ) -> tuple[str, int, list[str]] | None:
            url = build_local_meter_url(
                host, port, endpoint_template, meter_type, address
            )
            async with semaphore:
                try:
                    async with asyncio.timeout(2):
                        async with session.get(url) as resp:
                            if resp.status != 200:
                                return None
                            payload = await resp.json(content_type=None)
                except (aiohttp.ClientError, TimeoutError, ValueError):
                    return None

            if isinstance(payload, dict) and payload:
                return (meter_type, address, sorted(str(k) for k in payload))
            return None

        tasks = [
            _probe(meter_type, address)
            for meter_type in METER_TYPES
            for address in range(addr_start, addr_end + 1)
        ]
        results = await asyncio.gather(*tasks)
        discovered = [item for item in results if item is not None]
        discovered.sort(key=lambda item: (METER_TYPES.index(item[0]), item[1]))
        return discovered

    async def _fetch_cloud_meters(
        self, username: str, password: str, site_id: str
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        """Authenticate against Climkit Cloud API and retrieve site meters."""
        session = async_get_clientsession(self.hass)

        try:
            async with asyncio.timeout(15):
                auth_url = f"{CLOUD_API_BASE}/auth"
                async with session.post(
                    auth_url, json={"username": username, "password": password}
                ) as auth_resp:
                    if auth_resp.status in (401, 403):
                        return None, "invalid_auth"
                    if auth_resp.status != 200:
                        return None, "cannot_connect"
                    auth_data = await auth_resp.json(content_type=None)

                token = (
                    auth_data.get("access_token")
                    if isinstance(auth_data, dict)
                    else None
                )
                if not token:
                    return None, "invalid_auth"

                headers = {"Authorization": f"Bearer {token}"}
                meters_url = f"{CLOUD_API_BASE}/meter_info/{site_id}"
                async with session.get(meters_url, headers=headers) as meters_resp:
                    if meters_resp.status in (401, 403):
                        return None, "invalid_auth"
                    if meters_resp.status != 200:
                        return None, "cannot_connect"
                    meters_data = await meters_resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return None, "cannot_connect"

        if not isinstance(meters_data, list):
            return None, "cannot_connect"

        return meters_data, None
