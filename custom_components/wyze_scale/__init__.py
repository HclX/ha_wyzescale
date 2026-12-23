"""Wyze Scale (local BLE) - read-only sync through Home Assistant's Bluetooth stack (ESPHome proxies work)."""
from __future__ import annotations

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import WyzeScaleCoordinator

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
type WyzeScaleConfigEntry = ConfigEntry[WyzeScaleCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: WyzeScaleConfigEntry) -> bool:
    coordinator = WyzeScaleCoordinator(hass, entry)
    await coordinator.async_load()
    entry.runtime_data = coordinator
    entry.async_on_unload(bluetooth.async_register_callback(
        hass, coordinator.async_advertisement,
        bluetooth.BluetoothCallbackMatcher(address=entry.unique_id, connectable=True),
        bluetooth.BluetoothScanningMode.PASSIVE))
    entry.async_on_unload(entry.add_update_listener(_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_refresh_derived()   # entities exist now: back-fill statistics
    return True


async def _reload(hass: HomeAssistant, entry: WyzeScaleConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: WyzeScaleConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
