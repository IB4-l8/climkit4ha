"""Sensor platform for the Climkit (Local & Cloud) integration."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfVolume,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ClimkitCloudCoordinator, ClimkitConfigEntry, ClimkitLocalCoordinator
from .api import _to_float
from .const import (
    CONF_CONNECTION_MODE,
    CONF_HOST,
    CONF_PORT,
    CONF_SELECTED_METERS,
    CONF_SITE_ID,
    DEFAULT_PORT,
    DOMAIN,
    MODE_CLOUD,
    MODE_LOCAL,
    extract_climkit_id,
)

LOCAL_SENSOR_DESCRIPTIONS: dict[str, tuple[SensorEntityDescription, ...]] = {
    "electricity": (
        SensorEntityDescription(
            key="total_W",
            name="Power",
            native_unit_of_measurement=UnitOfPower.WATT,
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        SensorEntityDescription(
            key="en_im",
            name="Energy Imported",
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
        ),
        SensorEntityDescription(
            key="en_ex",
            name="Energy Exported",
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
        ),
        SensorEntityDescription(
            key="L1_a",
            name="Phase L1 Current",
            native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
            device_class=SensorDeviceClass.CURRENT,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        SensorEntityDescription(
            key="L2_a",
            name="Phase L2 Current",
            native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
            device_class=SensorDeviceClass.CURRENT,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        SensorEntityDescription(
            key="L3_a",
            name="Phase L3 Current",
            native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
            device_class=SensorDeviceClass.CURRENT,
            state_class=SensorStateClass.MEASUREMENT,
        ),
    ),
    "heating": (
        SensorEntityDescription(
            key="heat_energy_kwh",
            name="Heat Energy",
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
        ),
        SensorEntityDescription(
            key="power_kw",
            name="Thermal Power",
            native_unit_of_measurement=UnitOfPower.KILO_WATT,
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        SensorEntityDescription(
            key="flow_temp",
            name="Flow Temperature",
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        SensorEntityDescription(
            key="diff_temp",
            name="Temperature Difference",
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            device_class=None,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        SensorEntityDescription(
            key="vol_flow_m3_h",
            name="Volume Flow Rate",
            native_unit_of_measurement=UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR,
            device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
            state_class=SensorStateClass.MEASUREMENT,
        ),
    ),
    "hot_water": (
        SensorEntityDescription(
            key="vol_m3",
            name="Hot Water Volume",
            native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
            device_class=SensorDeviceClass.WATER,
            state_class=SensorStateClass.TOTAL_INCREASING,
        ),
    ),
    "cold_water": (
        SensorEntityDescription(
            key="vol_m3",
            name="Cold Water Volume",
            native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
            device_class=SensorDeviceClass.WATER,
            state_class=SensorStateClass.TOTAL_INCREASING,
        ),
    ),
}

CLOUD_SITE_DESCRIPTION = SensorEntityDescription(
    key="total_consumption",
    name="Total Consumption",
    native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
    device_class=SensorDeviceClass.ENERGY,
    state_class=SensorStateClass.TOTAL_INCREASING,
)

CLOUD_SITE_EXTRA_DESCRIPTIONS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="prod_total",
        name="Solar Production",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    SensorEntityDescription(
        key="from_ext",
        name="Grid Import",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    SensorEntityDescription(
        key="to_ext",
        name="Grid Export",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    SensorEntityDescription(
        key="self",
        name="Self-Consumption",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
)

CLOUD_METER_DESCRIPTIONS: dict[str, SensorEntityDescription] = {
    "electricity": SensorEntityDescription(
        key="electricity",
        name="Electricity Consumption",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    "heating": SensorEntityDescription(
        key="heating",
        name="Heating Consumption",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    "cooling": SensorEntityDescription(
        key="cooling",
        name="Cooling Consumption",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    "hot_water": SensorEntityDescription(
        key="hot_water",
        name="Hot Water Consumption",
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    "cold_water": SensorEntityDescription(
        key="cold_water",
        name="Cold Water Consumption",
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
}

CLOUD_METER_FALLBACK_DESCRIPTION = SensorEntityDescription(
    key="reading",
    name="Reading",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ClimkitConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Climkit sensors from a config entry."""
    coordinator = entry.runtime_data
    mode = entry.data.get(CONF_CONNECTION_MODE, MODE_CLOUD)
    selected_meters = [str(m) for m in entry.data.get(CONF_SELECTED_METERS, [])]
    entities: list[SensorEntity] = []

    if mode == MODE_LOCAL and isinstance(coordinator, ClimkitLocalCoordinator):
        host = entry.data[CONF_HOST]
        port = int(entry.data.get(CONF_PORT, DEFAULT_PORT))
        for meter_key in selected_meters:
            if ":" not in meter_key:
                continue
            meter_type, address = meter_key.split(":", 1)
            payload = coordinator.data.get(meter_key, {})
            for description in LOCAL_SENSOR_DESCRIPTIONS.get(meter_type, ()):
                if description.key in payload:
                    entities.append(
                        ClimkitLocalSensor(
                            coordinator=coordinator,
                            host=host,
                            port=port,
                            meter_key=meter_key,
                            meter_type=meter_type,
                            address=address,
                            description=description,
                        )
                    )
    elif isinstance(coordinator, ClimkitCloudCoordinator):
        site_id = entry.data[CONF_SITE_ID]
        site_info = coordinator.data.get("site", {})
        site_data = coordinator.data.get("site_data", {})
        site_name = (
            str(site_info.get("name")).strip()
            if isinstance(site_info, dict) and site_info.get("name")
            else f"Climkit Site {site_id}"
        )

        entities.append(
            ClimkitCloudSiteSensor(
                coordinator=coordinator,
                site_id=site_id,
                site_name=site_name,
                description=CLOUD_SITE_DESCRIPTION,
            )
        )

        if isinstance(site_data, dict):
            for description in CLOUD_SITE_EXTRA_DESCRIPTIONS:
                if description.key in site_data:
                    entities.append(
                        ClimkitCloudSiteSensor(
                            coordinator=coordinator,
                            site_id=site_id,
                            site_name=site_name,
                            description=description,
                        )
                    )

        for meter in coordinator.data.get("meters", []):
            if not isinstance(meter, dict):
                continue
            meter_id = extract_climkit_id(meter, "id", "_id", "meter_id")
            if meter_id is None or meter_id not in selected_meters:
                continue

            meter_type = str(meter.get("type", "unknown"))
            participant_name = str(meter.get("name") or f"Compteur {meter_id}")
            description = CLOUD_METER_DESCRIPTIONS.get(
                meter_type, CLOUD_METER_FALLBACK_DESCRIPTION
            )
            entities.append(
                ClimkitCloudMeterSensor(
                    coordinator=coordinator,
                    site_id=site_id,
                    participant_name=participant_name,
                    meter_id=meter_id,
                    description=description,
                )
            )

    async_add_entities(entities)


class ClimkitLocalSensor(CoordinatorEntity[ClimkitLocalCoordinator], SensorEntity):
    """Sensor entity backed by a local Climkit gateway meter."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ClimkitLocalCoordinator,
        host: str,
        port: int,
        meter_key: str,
        meter_type: str,
        address: str,
        description: SensorEntityDescription,
    ) -> None:
        """Initialize a local Climkit meter sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._meter_key = meter_key
        self._attr_unique_id = (
            f"climkit_local_{host}_{port}_{meter_type}_{address}_{description.key}"
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"local_{host}_{port}_{meter_type}_{address}")},
            name=f"Climkit {meter_type} #{address}",
            manufacturer="Climkit",
            model=meter_type,
            via_device=(DOMAIN, f"local_gateway_{host}_{port}"),
        )

    @property
    def available(self) -> bool:
        """Return False if the gateway reports the meter reading as invalid."""
        payload = self.coordinator.data.get(self._meter_key)
        return (
            super().available
            and isinstance(payload, dict)
            and payload.get("valid") is not False
        )

    @property
    def native_value(self) -> float | None:
        """Return the current numeric sensor value."""
        payload = self.coordinator.data.get(self._meter_key, {})
        if not isinstance(payload, dict):
            return None
        return _to_float(payload.get(self.entity_description.key))


class ClimkitCloudSiteSensor(CoordinatorEntity[ClimkitCloudCoordinator], SensorEntity):
    """Global site sensor backed by the Climkit Cloud API."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ClimkitCloudCoordinator,
        site_id: str,
        site_name: str,
        description: SensorEntityDescription,
    ) -> None:
        """Initialize the Climkit Cloud site sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"climkit_site_{site_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"site_{site_id}")},
            name=site_name,
            manufacturer="Climkit",
            model="Cloud Site",
        )

    @property
    def native_value(self) -> float | None:
        """Return the site metric value."""
        site_data = self.coordinator.data.get("site_data", {})
        if self.entity_description.key == "total_consumption":
            if isinstance(site_data, dict):
                value = _to_float(site_data.get("conso_total"))
                if value is not None:
                    return value
            site_info = self.coordinator.data.get("site", {})
            if isinstance(site_info, dict):
                return _to_float(site_info.get("total_consumption"))
            return None

        if not isinstance(site_data, dict):
            return None
        return _to_float(site_data.get(self.entity_description.key))


class ClimkitCloudMeterSensor(
    CoordinatorEntity[ClimkitCloudCoordinator], SensorEntity
):
    """Individual selected meter sensor backed by the Climkit Cloud API."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ClimkitCloudCoordinator,
        site_id: str,
        participant_name: str,
        meter_id: str,
        description: SensorEntityDescription,
    ) -> None:
        """Initialize a Climkit Cloud meter sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._meter_id = meter_id
        self._attr_unique_id = f"climkit_meter_{meter_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"meter_{meter_id}")},
            name=participant_name,
            manufacturer="Climkit",
            model=description.key,
            via_device=(DOMAIN, f"site_{site_id}"),
        )

    @property
    def native_value(self) -> float | None:
        """Return the current meter reading."""
        meter_readings = self.coordinator.data.get("meter_readings", {})
        if isinstance(meter_readings, dict) and self._meter_id in meter_readings:
            value = _to_float(meter_readings[self._meter_id])
            if value is not None:
                return value

        for meter in self.coordinator.data.get("meters", []):
            if not isinstance(meter, dict):
                continue
            if extract_climkit_id(meter, "id", "_id", "meter_id") == self._meter_id:
                raw_value = meter.get("last_value")
                if raw_value is None:
                    raw_value = meter.get("reading")
                return _to_float(raw_value)
        return None
