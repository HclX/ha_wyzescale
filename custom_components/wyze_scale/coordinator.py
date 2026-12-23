"""Coordinator: notices the scale's advertisements, does a short read-only sync at most every poll interval,
deduplicates weigh-ins and attributes them to Home Assistant profiles."""
from __future__ import annotations

import asyncio
import base64
import logging
import time
from datetime import timedelta

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .client import ScaleAuthError, ScaleRecord, ScaleSession
from .const import (CONF_DEVICE_KEY, CONF_POLL_MINUTES, CONF_PROFILES, CONF_TOLERANCE, DEFAULT_POLL_MINUTES,
                    DEFAULT_TOLERANCE_KG, DOMAIN, EVENT_MEASUREMENT, GUEST_ID)
from .profiles import Profile, attribute_and_track

_LOGGER = logging.getLogger(__name__)
SEEN_LIMIT = 2000                       # remembered weigh-in keys (the scale stores far fewer)


def _measurement_dict(rec: ScaleRecord) -> dict:
    m = rec.measurement
    return {"weight_kg": m.weight, "body_fat_pct": m.body_fit_percentage or None, "muscle_kg": m.muscle_mas or None,
            "bone": m.bone_salt_content or None, "protein_pct": m.protein_rate or None,
            "impedance": m.impedance[0] if m.impedance and m.impedance[0] else None,
            "timestamp": m.timestamp, "scale_user_id": rec.scale_user_id, "data_shape": m.data_shape}


class WyzeScaleCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=f"{DOMAIN} {entry.unique_id}", update_interval=None)
        self.entry = entry
        self.address: str = entry.unique_id
        self._key = base64.b64decode(entry.data[CONF_DEVICE_KEY])
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._lock = asyncio.Lock()
        self._last_attempt = 0.0
        self.state: dict = {"seen": [], "refs": {}, "latest": {}, "battery": None, "last_sync": None,
                            "last_error": None, "fw": None}
        opts = entry.options
        self.poll_seconds = 60 * int(opts.get(CONF_POLL_MINUTES, DEFAULT_POLL_MINUTES))
        tol = float(opts.get(CONF_TOLERANCE, DEFAULT_TOLERANCE_KG))
        self.profiles = [Profile.from_dict({"tolerance_kg": tol, **p}) for p in opts.get(CONF_PROFILES, [])]

    @property
    def profile_ids(self) -> list[str]:
        return [p.id for p in self.profiles] + [GUEST_ID]

    def profile_name(self, pid: str) -> str:
        return next((p.name for p in self.profiles if p.id == pid), "访客")

    async def async_load(self) -> None:
        if saved := await self._store.async_load():
            self.state.update(saved)
        for p in self.profiles:                  # tracked reference weights survive restarts
            if p.id in self.state["refs"]:
                p.reference_kg = self.state["refs"][p.id]
        self.async_set_updated_data(self.state)

    @callback
    def async_advertisement(self, service_info: bluetooth.BluetoothServiceInfoBleak,
                            change: bluetooth.BluetoothChange) -> None:
        if time.monotonic() - self._last_attempt >= self.poll_seconds and not self._lock.locked():
            self.entry.async_create_background_task(self.hass, self.async_sync(), f"{DOMAIN} sync")

    async def async_sync(self, *, force: bool = False) -> None:
        if self._lock.locked():
            return
        async with self._lock:
            if not force and time.monotonic() - self._last_attempt < self.poll_seconds:
                return
            self._last_attempt = time.monotonic()
            device = bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)
            if device is None:
                self._set_error("scale not in range of a connectable Bluetooth adapter/proxy")
                return
            client = None
            try:
                client = await establish_connection(BleakClientWithServiceCache, device, self.address, max_attempts=3)
                result = await ScaleSession(client, self._key).sync()
            except ScaleAuthError as err:
                self._set_error(f"authentication failed ({err}); the scale was probably re-paired - update the key")
                return
            except Exception as err:  # noqa: BLE001 - BLE failures are expected at the edge of range
                self._set_error(f"sync failed: {err!r}")
                return
            finally:
                if client is not None:
                    try:
                        await client.disconnect()
                    except Exception:  # noqa: BLE001
                        pass
            self._process(result)

    def _set_error(self, msg: str) -> None:
        _LOGGER.info("%s: %s", self.address, msg)
        self.state["last_error"] = msg
        self.async_set_updated_data(self.state)

    def _process(self, result) -> None:
        first_sync = not self.state["seen"]
        seen = set(self.state["seen"])
        new = sorted((r for r in result.records if r.key not in seen), key=lambda r: r.measurement.timestamp)
        for rec in new:
            pid = attribute_and_track(rec.measurement.weight, rec.scale_user_id, self.profiles)
            data = _measurement_dict(rec)
            prev = self.state["latest"].get(pid)
            if not prev or data["timestamp"] >= prev["timestamp"]:
                self.state["latest"][pid] = data
            if not first_sync:                   # the first sync only imports what is already on the scale
                self.hass.bus.async_fire(EVENT_MEASUREMENT, {"entry_id": self.entry.entry_id, "profile": pid,
                                                             "name": self.profile_name(pid), **data})
            seen.add(rec.key)
        self.state["seen"] = sorted(seen, key=lambda k: int(k.split(":")[0]))[-SEEN_LIMIT:]
        self.state["refs"] = {p.id: p.reference_kg for p in self.profiles}
        self.state["battery"] = result.battery
        self.state["fw"] = result.device.fw_ver if result.device else None
        self.state["last_sync"] = dt_util.utcnow().isoformat()
        self.state["last_error"] = None
        _LOGGER.debug("%s: sync ok, %d records, %d new", self.address, len(result.records), len(new))
        self.hass.async_create_task(self._store.async_save(self.state))
        self.async_set_updated_data(self.state)

    @property
    def poll_interval(self) -> timedelta:
        return timedelta(seconds=self.poll_seconds)
