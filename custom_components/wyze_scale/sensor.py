"""Per-profile body measurement sensors plus scale battery / last sync."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (SensorDeviceClass, SensorEntity, SensorEntityDescription,
                                             SensorStateClass)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfMass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import WyzeScaleConfigEntry
from .const import DOMAIN
from .coordinator import WyzeScaleCoordinator


@dataclass(frozen=True, kw_only=True)
class MeasureDesc(SensorEntityDescription):
    value: Callable[[dict], object]


MEASURES = (
    MeasureDesc(key="weight", translation_key="weight", device_class=SensorDeviceClass.WEIGHT,
                native_unit_of_measurement=UnitOfMass.KILOGRAMS, state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=1, value=lambda d: d.get("weight_kg")),
    MeasureDesc(key="body_fat", translation_key="body_fat", native_unit_of_measurement=PERCENTAGE,
                state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
                value=lambda d: d.get("body_fat_pct")),
    MeasureDesc(key="muscle", translation_key="muscle", device_class=SensorDeviceClass.WEIGHT,
                native_unit_of_measurement=UnitOfMass.KILOGRAMS, state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=1, value=lambda d: d.get("muscle_kg")),
    MeasureDesc(key="impedance", translation_key="impedance", native_unit_of_measurement="Ω",
                state_class=SensorStateClass.MEASUREMENT, entity_registry_enabled_default=False,
                value=lambda d: d.get("impedance")),
    MeasureDesc(key="last_weigh_in", translation_key="last_weigh_in", device_class=SensorDeviceClass.TIMESTAMP,
                value=lambda d: dt_util.utc_from_timestamp(d["timestamp"]) if d.get("timestamp") else None),
)


async def async_setup_entry(hass: HomeAssistant, entry: WyzeScaleConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    entities: list[SensorEntity] = [ProfileSensor(coord, pid, d) for pid in coord.profile_ids for d in MEASURES]
    entities += [BatterySensor(coord), LastSyncSensor(coord)]
    async_add_entities(entities)


class _Base(CoordinatorEntity[WyzeScaleCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coord: WyzeScaleCoordinator) -> None:
        super().__init__(coord)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coord.address)},
                                            connections={(CONNECTION_BLUETOOTH, coord.address)},
                                            manufacturer="Wyze", model="Wyze Scale (iHealth HS2S)",
                                            name=coord.entry.title, sw_version=coord.state.get("fw"))


class ProfileSensor(_Base, SensorEntity):
    entity_description: MeasureDesc

    def __init__(self, coord: WyzeScaleCoordinator, pid: str, desc: MeasureDesc) -> None:
        super().__init__(coord)
        self.entity_description = desc
        self._pid = pid
        self._attr_unique_id = f"{coord.address}_{pid}_{desc.key}"
        self._attr_translation_placeholders = {"profile": coord.profile_name(pid)}

    @property
    def native_value(self):
        d = self.coordinator.state["latest"].get(self._pid)
        return self.entity_description.value(d) if d else None


class BatterySensor(_Base, SensorEntity):
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "battery"

    def __init__(self, coord: WyzeScaleCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.address}_battery"

    @property
    def native_value(self):
        return self.coordinator.state.get("battery")


class LastSyncSensor(_Base, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "last_sync"

    def __init__(self, coord: WyzeScaleCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.address}_last_sync"

    @property
    def native_value(self):
        v = self.coordinator.state.get("last_sync")
        return dt_util.parse_datetime(v) if v else None

    @property
    def extra_state_attributes(self):
        return {"last_error": self.coordinator.state.get("last_error")}
