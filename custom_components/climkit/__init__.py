import logging
from datetime import timedelta
import async_timeout
import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

from .const import DOMAIN, CONF_SITE_ID, SCAN_INTERVAL_MINUTES

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ["sensor"]

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Climkit from a config entry."""
    username = entry.data[CONF_USERNAME]
    password = entry.data[CONF_PASSWORD]
    site_id = entry.data[CONF_SITE_ID]

    session = aiohttp.ClientSession()

    async def async_update_data():
        try:
            async with async_timeout.timeout(10):
                auth_url = "https://api.climkit.io/v1/auth"
                auth_resp = await session.post(auth_url, json={"username": username, "password": password})
                auth_data = await auth_resp.json()
                token = auth_data.get("access_token")
                
                headers = {
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json"
                }

                site_url = f"https://api.climkit.io/v1/installation_infos/{site_id}"
                site_resp = await session.get(site_url, headers=headers)
                site_info = await site_resp.json()

                meters_url = f"https://api.climkit.io/v1/meter_info/{site_id}"
                meters_resp = await session.get(meters_url, headers=headers)
                meters_data = await meters_resp.json()

                return {
                    "site": site_info,
                    "meters": meters_data
                }
        except Exception as err:
            raise UpdateFailed(f"Climkit API Error: {err}") from err

    coordinator = DataUpdateCoordinator(
        hass,
        _LOGGER,
        name=f"Climkit {site_id}",
        update_method=async_update_data,
        update_interval=timedelta(minutes=SCAN_INTERVAL_MINUTES),
    )

    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        "session": session
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        data = hass.data[DOMAIN].pop(entry.entry_id)
        await data["session"].close()
    return unload_ok