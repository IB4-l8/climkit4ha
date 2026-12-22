"""Config flow for the Climkit (Local & Cloud) integration."""

from __future__ import annotations

from typing import Any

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

from .api import (
    ClimkitApiError,
    ClimkitAuthError,
    ClimkitCannotConnectError,
    ClimkitCloudClient,
    ClimkitRateLimitError,
    ClimkitSiteNotFoundError,
    discover_local_meters,
)
from .const import (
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
    MIN_CLOUD_SCAN_INTERVAL,
    MIN_LOCAL_SCAN_INTERVAL,
    MODE_CLOUD,
    MODE_LOCAL,
    extract_climkit_id,
    parse_host_and_port,
    validate_endpoint_template,
)


class ClimkitConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Climkit."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the Climkit config flow."""
        self._local_config: dict[str, Any] = {}
        self._local_discovered: list[tuple[str, int, list[str]]] = []
        self._cloud_config: dict[str, Any] = {}
        self._cloud_client: ClimkitCloudClient | None = None
        self._cloud_sites: list[dict[str, Any]] = []
        self._cloud_site_name: str = ""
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
            explicit_port = int(user_input[CONF_PORT])
            host, parsed_port = parse_host_and_port(user_input[CONF_HOST], None)
            if parsed_port is not None and explicit_port == DEFAULT_PORT:
                port = parsed_port
            else:
                port = explicit_port

            endpoint_template = user_input[CONF_ENDPOINT_TEMPLATE].strip()
            scan_interval = int(user_input[CONF_SCAN_INTERVAL])
            addr_start = int(user_input[CONF_ADDR_START])
            addr_end = int(user_input[CONF_ADDR_END])

            if not host:
                errors["base"] = "cannot_connect"
            elif addr_start > addr_end:
                errors["base"] = "invalid_range"
            elif not validate_endpoint_template(endpoint_template):
                errors["base"] = "invalid_endpoint_template"

            if not errors:
                await self.async_set_unique_id(f"climkit_local_{host}_{port}")
                self._abort_if_unique_id_configured()

                session = async_get_clientsession(self.hass)
                discovered, effective_template = await discover_local_meters(
                    session, host, port, endpoint_template, addr_start, addr_end
                )
                if not discovered:
                    errors["base"] = "cannot_connect"
                else:
                    self._local_config = {
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_ENDPOINT_TEMPLATE: effective_template,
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
        """Handle Climkit Cloud API credentials and optional site ID."""
        errors: dict[str, str] = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            site_id = str(user_input.get(CONF_SITE_ID, "")).strip()
            scan_interval = int(user_input[CONF_SCAN_INTERVAL])

            if not username or not password:
                errors["base"] = "invalid_auth"
            else:
                client = ClimkitCloudClient(
                    async_get_clientsession(self.hass), username, password
                )
                self._cloud_client = client
                try:
                    if not site_id:
                        installations = await client.async_get_installations()
                        if not installations:
                            errors["base"] = "no_sites_found"
                        else:
                            self._cloud_config = {
                                CONF_USERNAME: username,
                                CONF_PASSWORD: password,
                                CONF_SCAN_INTERVAL: scan_interval,
                            }
                            self._cloud_sites = installations
                            return await self.async_step_cloud_site()
                    else:
                        (
                            resolved_site_id,
                            site_info,
                            meters,
                        ) = await client.async_resolve_site_and_meters(site_id)
                        await self.async_set_unique_id(
                            f"climkit_cloud_{resolved_site_id}"
                        )
                        self._abort_if_unique_id_configured()

                        self._cloud_config = {
                            CONF_USERNAME: username,
                            CONF_PASSWORD: password,
                            CONF_SITE_ID: resolved_site_id,
                            CONF_SCAN_INTERVAL: scan_interval,
                        }
                        self._cloud_site_name = str(site_info.get("name") or "").strip()
                        self._cloud_discovered = meters
                        return await self.async_step_cloud_meters()
                except ClimkitAuthError:
                    errors["base"] = "invalid_auth"
                except ClimkitSiteNotFoundError:
                    errors["base"] = "site_not_found"
                except ClimkitRateLimitError:
                    errors["base"] = "rate_limited"
                except (ClimkitCannotConnectError, ClimkitApiError):
                    errors["base"] = "cannot_connect"

        data_schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Optional(CONF_SITE_ID, default=""): str,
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

    async def async_step_cloud_site(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle selection of an authorized Climkit Cloud site."""
        errors: dict[str, str] = {}

        if user_input is not None:
            selected_site_id = str(user_input.get(CONF_SITE_ID, "")).strip()
            if not selected_site_id:
                errors["base"] = "site_not_found"
            else:
                site_name = ""
                for site in self._cloud_sites:
                    sid = extract_climkit_id(
                        site, "id", "_id", "site_id", "site_ref"
                    )
                    if sid == selected_site_id:
                        site_name = str(site.get("name") or "").strip()
                        break

                await self.async_set_unique_id(f"climkit_cloud_{selected_site_id}")
                self._abort_if_unique_id_configured()

                client = self._cloud_client or ClimkitCloudClient(
                    async_get_clientsession(self.hass),
                    self._cloud_config[CONF_USERNAME],
                    self._cloud_config[CONF_PASSWORD],
                )
                self._cloud_client = client

                try:
                    meters = await client.async_get_meters(selected_site_id)
                except ClimkitAuthError:
                    errors["base"] = "invalid_auth"
                except ClimkitSiteNotFoundError:
                    errors["base"] = "site_not_found"
                except ClimkitRateLimitError:
                    errors["base"] = "rate_limited"
                except (ClimkitCannotConnectError, ClimkitApiError):
                    errors["base"] = "cannot_connect"
                else:
                    self._cloud_config[CONF_SITE_ID] = selected_site_id
                    self._cloud_site_name = site_name
                    self._cloud_discovered = meters
                    return await self.async_step_cloud_meters()

        options: list[dict[str, str]] = []
        for site in self._cloud_sites:
            sid = extract_climkit_id(site, "id", "_id", "site_id", "site_ref")
            if sid is None:
                continue
            name = str(site.get("name") or "").strip()
            site_ref = str(site.get("site_ref") or "").strip()
            if name and site_ref and site_ref != name:
                label = f"{name} ({site_ref})"
            elif name:
                label = name
            elif site_ref:
                label = site_ref
            else:
                label = sid
            options.append({"value": sid, "label": label})

        site_schema = vol.Schema(
            {
                vol.Required(CONF_SITE_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                        multiple=False,
                    )
                )
            }
        )

        return self.async_show_form(
            step_id="cloud_site",
            data_schema=site_schema,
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
                title_target = self._cloud_site_name or site_id
                return self.async_create_entry(
                    title=f"Climkit Cloud ({title_target})",
                    data={
                        CONF_CONNECTION_MODE: MODE_CLOUD,
                        **self._cloud_config,
                        CONF_SELECTED_METERS: selected,
                    },
                )

        options: list[dict[str, str]] = []
        for meter in self._cloud_discovered:
            if not isinstance(meter, dict):
                continue
            meter_id = extract_climkit_id(meter, "id", "_id", "meter_id")
            if meter_id is None:
                continue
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
