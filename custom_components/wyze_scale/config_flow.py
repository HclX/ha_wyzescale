"""Config flow: Bluetooth discovery (or manual pick) + device key; options: poll interval and HA profiles."""
from __future__ import annotations

import base64
import binascii
import uuid
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak, async_discovered_service_info
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (ADV_SERVICE_UUID, CONF_DEVICE_KEY, CONF_POLL_MINUTES, CONF_PROFILES, CONF_TOLERANCE,
                    DEFAULT_POLL_MINUTES, DEFAULT_TOLERANCE_KG, DOMAIN)


def _valid_key(key: str) -> bool:
    try:
        return len(base64.b64decode(key.strip(), validate=True)) == 16
    except (binascii.Error, ValueError):
        return False


class WyzeScaleConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._address: str | None = None

    async def async_step_bluetooth(self, discovery_info: BluetoothServiceInfoBleak) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._address = discovery_info.address
        self.context["title_placeholders"] = {"address": discovery_info.address}
        return await self.async_step_key()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            await self.async_set_unique_id(user_input["address"])
            self._abort_if_unique_id_configured()
            self._address = user_input["address"]
            return await self.async_step_key()
        current = self._async_current_ids()
        found = {i.address: f"{i.name} ({i.address}, {i.rssi} dBm)" for i in async_discovered_service_info(self.hass)
                 if ADV_SERVICE_UUID in i.service_uuids and i.address not in current}
        if not found:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(step_id="user", data_schema=vol.Schema({vol.Required("address"): vol.In(found)}))

    async def async_step_key(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            if _valid_key(user_input[CONF_DEVICE_KEY]):
                return self.async_create_entry(title=user_input.get("name") or "Wyze 体重秤",
                                               data={CONF_DEVICE_KEY: user_input[CONF_DEVICE_KEY].strip()},
                                               options={CONF_POLL_MINUTES: DEFAULT_POLL_MINUTES,
                                                        CONF_TOLERANCE: DEFAULT_TOLERANCE_KG, CONF_PROFILES: []})
            errors[CONF_DEVICE_KEY] = "invalid_key"
        return self.async_show_form(
            step_id="key", errors=errors, description_placeholders={"address": self._address or ""},
            data_schema=vol.Schema({vol.Required(CONF_DEVICE_KEY): str, vol.Optional("name", default="Wyze 体重秤"): str}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return WyzeScaleOptionsFlow()


class WyzeScaleOptionsFlow(OptionsFlow):
    """Menu: general settings, add a profile, remove a profile."""

    def _opts(self) -> dict:
        return {CONF_POLL_MINUTES: DEFAULT_POLL_MINUTES, CONF_TOLERANCE: DEFAULT_TOLERANCE_KG, CONF_PROFILES: [],
                **self.config_entry.options}

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        menu = ["settings", "add_profile"]
        if self._opts()[CONF_PROFILES]:
            menu.append("remove_profile")
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_settings(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            return self.async_create_entry(data={**opts, **user_input})
        return self.async_show_form(step_id="settings", data_schema=vol.Schema({
            vol.Required(CONF_POLL_MINUTES, default=opts[CONF_POLL_MINUTES]): vol.All(int, vol.Range(min=5, max=1440)),
            vol.Required(CONF_TOLERANCE, default=opts[CONF_TOLERANCE]): vol.All(vol.Coerce(float), vol.Range(min=0.5, max=20)),
        }))

    async def async_step_add_profile(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            ids = [x.strip() for x in user_input.get("scale_user_ids", "").split(",") if x.strip()]
            prof = {"id": uuid.uuid4().hex[:8], "name": user_input["name"],
                    "reference_kg": float(user_input["reference_kg"]), "scale_user_ids": ids}
            if user_input.get("tolerance_kg"):
                prof["tolerance_kg"] = float(user_input["tolerance_kg"])
            return self.async_create_entry(data={**opts, CONF_PROFILES: [*opts[CONF_PROFILES], prof]})
        return self.async_show_form(step_id="add_profile", data_schema=vol.Schema({
            vol.Required("name"): str,
            vol.Required("reference_kg"): selector.NumberSelector(selector.NumberSelectorConfig(
                min=2, max=250, step=0.1, unit_of_measurement="kg", mode=selector.NumberSelectorMode.BOX)),
            vol.Optional("tolerance_kg"): selector.NumberSelector(selector.NumberSelectorConfig(
                min=0.5, max=20, step=0.5, unit_of_measurement="kg", mode=selector.NumberSelectorMode.BOX)),
            vol.Optional("scale_user_ids", default=""): str,
        }))

    async def async_step_remove_profile(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            keep = [p for p in opts[CONF_PROFILES] if p["id"] not in user_input["profiles"]]
            return self.async_create_entry(data={**opts, CONF_PROFILES: keep})
        choices = {p["id"]: f"{p['name']} ({p['reference_kg']} kg)" for p in opts[CONF_PROFILES]}
        return self.async_show_form(step_id="remove_profile", data_schema=vol.Schema({
            vol.Required("profiles"): selector.SelectSelector(selector.SelectSelectorConfig(
                options=[{"value": k, "label": v} for k, v in choices.items()], multiple=True)),
        }))
