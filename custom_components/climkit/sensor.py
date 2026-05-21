from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, CONF_SITE_ID, CONF_SELECTED_METERS

async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Climkit sensors."""
    config_data = hass.data[DOMAIN][entry.entry_id]
    coordinator = config_data["coordinator"]
    site_id = entry.data[CONF_SITE_ID]
    selected_meters = entry.data.get(CONF_SELECTED_METERS, [])
    
    entities = []

    # Site Sensor
    entities.append(ClimkitSiteSensor(coordinator, site_id, "Total Consumption", "total_consumption"))

    # Meter Sensors
    for meter in coordinator.data.get("meters", []):
        meter_id = str(meter.get("id"))
        
        if meter_id not in selected_meters:
            continue

        meter_type = meter.get("type")
        participant_name = meter.get("name", f"Teilnehmer {meter_id}")

        entities.append(
            ClimkitMeterSensor(coordinator, site_id, participant_name, meter_id, meter_type)
        )

    async_add_entities(entities, True)


class ClimkitSiteSensor(CoordinatorEntity, SensorEntity):
    """Global site sensor."""

    def __init__(self, coordinator, site_id, name, data_key):
        super().__init__(coordinator)
        self._site_id = site_id
        self._data_key = data_key
        self._attr_name = f"Climkit Liegenschaft {name}"
        self._attr_unique_id = f"climkit_site_{site_id}_{data_key}"
        
        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"site_{site_id}")},
            "name": f"Climkit Liegenschaft {site_id}",
            "manufacturer": "Climkit",
        }

    @property
    def state(self):
        return self.coordinator.data["site"].get(self._data_key)


class ClimkitMeterSensor(CoordinatorEntity, SensorEntity):
    """Individual selected participant sensor."""

    def __init__(self, coordinator, site_id, participant_name, meter_id, meter_type):
        super().__init__(coordinator)
        self._meter_id = meter_id
        self._attr_name = f"Climkit {participant_name} ({meter_type})"
        self._attr_unique_id = f"climkit_meter_{meter_id}"

        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"meter_{meter_id}")},
            "name": f"Teilnehmer: {participant_name}",
            "manufacturer": "Climkit",
            "via_device": (DOMAIN, f"site_{site_id}"),
        }

        if meter_type == "electricity":
            self._attr_device_class = SensorDeviceClass.ENERGY
            self._attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        elif meter_type in ["cold_water", "hot_water"]:
            self._attr_device_class = SensorDeviceClass.WATER
            self._attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        elif meter_type == "heating":
            self._attr_device_class = SensorDeviceClass.ENERGY
            self._attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING

    @property
    def state(self):
        for m in self.coordinator.data.get("meters", []):
            if str(m.get("id")) == self._meter_id:
                return m.get("last_value") or m.get("reading")
        return None