"""Wyze Scale (local BLE) - read-only sync through Home Assistant's Bluetooth stack (ESPHome proxies work)."""
from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, GUEST_ID, SERVICE_IMPORT
from .coordinator import WyzeScaleCoordinator
from .util import normalise_rows, read_rows

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
type WyzeScaleConfigEntry = ConfigEntry[WyzeScaleCoordinator]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

IMPORT_SCHEMA = vol.Schema({
    vol.Required("member"): cv.string,             # member name (as shown) or member id
    vol.Required("file"): cv.string,               # path inside the config directory (.json / .jsonl / .csv)
    vol.Optional("config_entry_id"): cv.string,
    vol.Optional("unit", default="auto"): vol.In(["auto", "kg", "lb"]),
})


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    async def _import(call: ServiceCall) -> ServiceResponse:
        entries = [e for e in hass.config_entries.async_loaded_entries(DOMAIN)
                   if not call.data.get("config_entry_id") or e.entry_id == call.data["config_entry_id"]]
        if len(entries) != 1:
            raise ServiceValidationError("pick exactly one scale with config_entry_id")
        coord: WyzeScaleCoordinator = entries[0].runtime_data
        want = call.data["member"].strip()
        mid = next((m["id"] for m in coord.active_members()
                    if want in (m["id"], m.get("name"), coord.member_label(m["id"]))), None)
        if mid is None and want.lower() in (GUEST_ID, coord.member_label(GUEST_ID).lower()):
            mid = GUEST_ID
        if mid is None:
            raise ServiceValidationError(f"unknown member {want!r}")
        path = Path(hass.config.path(call.data["file"])).resolve()
        if not str(path).startswith(str(Path(hass.config.config_dir).resolve())):
            raise ServiceValidationError("file must be inside the config directory")
        rows = await hass.async_add_executor_job(read_rows, path)
        rows = normalise_rows(rows, call.data["unit"])
        added = coord.import_records(mid, rows)
        return {"read": len(rows), "added": added, "member": coord.member_label(mid)}

    hass.services.async_register(DOMAIN, SERVICE_IMPORT, _import, schema=IMPORT_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: WyzeScaleConfigEntry) -> bool:
    coordinator = WyzeScaleCoordinator(hass, entry)
    await coordinator.async_load()
    entry.runtime_data = coordinator
    entry.async_on_unload(bluetooth.async_register_callback(
        hass, coordinator.async_advertisement,
        bluetooth.BluetoothCallbackMatcher(address=entry.unique_id, connectable=True),
        bluetooth.BluetoothScanningMode.PASSIVE))
    entry.async_on_unload(coordinator.async_start_schedule())
    entry.async_on_unload(entry.add_update_listener(_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_refresh_derived()   # entities exist now: back-fill statistics
    return True


async def _reload(hass: HomeAssistant, entry: WyzeScaleConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: WyzeScaleConfigEntry) -> bool:
    await entry.runtime_data.async_save_now()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
