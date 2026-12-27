"""Per-member body measurement sensors (members appear automatically) plus scale battery / last sync."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (SensorDeviceClass, SensorEntity, SensorEntityDescription,
                                             SensorStateClass)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfMass
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import WyzeScaleConfigEntry
from .const import DOMAIN, GUEST_ID
from .coordinator import WyzeScaleCoordinator


@dataclass(frozen=True, kw_only=True)
class MeasureDesc(SensorEntityDescription):
    value: Callable[[dict], object]


MEASURES = (
    MeasureDesc(key="weight", device_class=SensorDeviceClass.WEIGHT, native_unit_of_measurement=UnitOfMass.KILOGRAMS,
                state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
                value=lambda d: d.get("weight_kg")),
    MeasureDesc(key="body_fat", native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=1, icon="mdi:percent", value=lambda d: d.get("body_fat_pct")),
    MeasureDesc(key="muscle", device_class=SensorDeviceClass.WEIGHT, native_unit_of_measurement=UnitOfMass.KILOGRAMS,
                state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
                value=lambda d: d.get("muscle_kg")),
    MeasureDesc(key="impedance", native_unit_of_measurement="Ω", state_class=SensorStateClass.MEASUREMENT,
                entity_registry_enabled_default=False, icon="mdi:omega", value=lambda d: d.get("impedance")),
    MeasureDesc(key="last_weigh_in", device_class=SensorDeviceClass.TIMESTAMP,
                value=lambda d: dt_util.utc_from_timestamp(d["ts"]) if d.get("ts") else None),
)


async def async_setup_entry(hass: HomeAssistant, entry: WyzeScaleConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    ents: list[SensorEntity] = [MemberSensor(coord, GUEST_ID, "guest", d) for d in MEASURES]
    for m in coord.members:                      # ignored/merged members keep (unavailable) entities until removed
        ents += [MemberSensor(coord, m["id"], m["slot"], d) for d in MEASURES]
    ents += [BatterySensor(coord), LastSyncSensor(coord)]
    async_add_entities(ents)

    @callback
    def _new_members(added: list[dict]) -> None:
        async_add_entities([MemberSensor(coord, m["id"], m["slot"], d) for m in added for d in MEASURES])

    entry.async_on_unload(coord.add_member_listener(_new_members))


class ScaleEntity(CoordinatorEntity[WyzeScaleCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coord: WyzeScaleCoordinator) -> None:
        super().__init__(coord)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coord.address)},
                                            connections={(CONNECTION_BLUETOOTH, coord.address)},
                                            manufacturer="Wyze", model="Wyze Scale (iHealth HS2S)",
                                            name=coord.entry.title, sw_version=coord.device.get("fw"))


class MemberSensor(ScaleEntity, SensorEntity):
    entity_description: MeasureDesc

    def __init__(self, coord: WyzeScaleCoordinator, mid: str, slot: str, desc: MeasureDesc) -> None:
        super().__init__(coord)
        self.entity_description = desc
        self._mid = mid
        self._attr_unique_id = f"{coord.address}_{mid}_{desc.key}"
        self.entity_id = f"sensor.scale_{slot}_{desc.key}"   # stable English ids; names follow the member

    @property
    def name(self) -> str:
        return f"{self.coordinator.member_label(self._mid)} {self.coordinator.labels[self.entity_description.key]}"

    @property
    def available(self) -> bool:
        if self._mid == GUEST_ID:
            return True
        m = self.coordinator.member(self._mid)
        return bool(m) and not m.get("ignored")

    @property
    def native_value(self):
        d = self.coordinator.latest.get(self._mid)
        return self.entity_description.value(d) if d else None

    @property
    def extra_state_attributes(self):
        if self.entity_description.key != "weight":
            return None
        attrs = {"weigh_ins": self.coordinator.counts.get(self._mid, 0),
                 "recent": self.coordinator.recent.get(self._mid, [])}
        m = self.coordinator.member(self._mid)
        if m:
            attrs.update({k: m.get(k) for k in ("person", "height_cm", "age", "sex") if m.get(k)})
        return attrs


class BatterySensor(ScaleEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "battery"

    def __init__(self, coord: WyzeScaleCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.address}_battery"

    @property
    def native_value(self):
        return self.coordinator.device.get("battery")


class LastSyncSensor(ScaleEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "last_sync"

    def __init__(self, coord: WyzeScaleCoordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.address}_last_sync"

    @property
    def native_value(self):
        v = self.coordinator.device.get("last_sync")
        return dt_util.parse_datetime(v) if v else None

    @property
    def extra_state_attributes(self):
        return {"last_error": self.coordinator.device.get("last_error"),
                "stored_weigh_ins": len(self.coordinator.records)}
