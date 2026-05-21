import voluptuous as vol
import aiohttp
import async_timeout
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode

from .const import DOMAIN, CONF_SITE_ID, CONF_SELECTED_METERS

class ClimkitConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Climkit."""

    VERSION = 1

    def __init__(self):
        """Initialize flow."""
        self.init_info = {}
        self.discovered_meters = []

    async def async_step_user(self, user_input=None):
        """Step 1: Credentials."""
        errors = {}

        if user_input is not None:
            meters = await self._fetch_available_meters(
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
                user_input[CONF_SITE_ID]
            )

            if meters is not None:
                self.init_info = user_input
                self.discovered_meters = meters
                return await self.async_step_meters()
            else:
                errors["base"] = "invalid_auth"

        data_schema = vol.Schema({
            vol.Required(CONF_USERNAME): str,
            vol.Required(CONF_PASSWORD): str,
            vol.Required(CONF_SITE_ID): str,
        })

        return self.async_show_form(
            step_id="user", data_schema=data_schema, errors=errors
        )

    async def async_step_meters(self, user_input=None):
        """Step 2: Meter Selection."""
        if user_input is not None:
            complete_data = {
                **self.init_info,
                CONF_SELECTED_METERS: user_input[CONF_SELECTED_METERS]
            }
            return self.async_create_entry(
                title=f"Liegenschaft {self.init_info[CONF_SITE_ID]}",
                data=complete_data
            )

        options = []
        default_selection = []
        for meter in self.discovered_meters:
            meter_id = str(meter.get("id"))
            name = meter.get("name", f"Teilnehmer {meter_id}")
            m_type = meter.get("type", "unknown")
            
            options.append({"value": meter_id, "label": f"{name} ({m_type})"})
            default_selection.append(meter_id)

        meters_schema = vol.Schema({
            vol.Required(CONF_SELECTED_METERS, default=default_selection): SelectSelector(
                SelectSelectorConfig(
                    options=options,
                    mode=SelectSelectorMode.LIST,
                    multiple=True
                )
            )
        })

        return self.async_show_form(
            step_id="meters", data_schema=meters_schema
        )

    async def _fetch_available_meters(self, username, password, site_id):
        """Fetch available meters to test credentials."""
        try:
            async with aiohttp.ClientSession() as session:
                async with async_timeout.timeout(10):
                    auth_url = "https://api.climkit.io/v1/auth"
                    resp = await session.post(auth_url, json={"username": username, "password": password})
                    if resp.status != 200:
                        return None
                    
                    auth_data = await resp.json()
                    token = auth_data.get("access_token")

                    headers = {"Authorization": f"Bearer {token}"}
                    meters_url = f"https://api.climkit.io/v1/meter_info/{site_id}"
                    meters_resp = await session.get(meters_url, headers=headers)
                    
                    if meters_resp.status == 200:
                        return await meters_resp.json()
        except Exception:
            pass
        return None