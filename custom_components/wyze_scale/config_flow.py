"""Config flow: Bluetooth discovery (or manual pick) + device key; options: poll interval and HA profiles."""
from __future__ import annotations

import base64
import binascii
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak, async_discovered_service_info
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (ADV_SERVICE_UUID, CONF_DEVICE_KEY, CONF_LANGUAGE, CONF_MIN_COUNT, CONF_MIN_SPAN_DAYS,
                    CONF_POLL_MINUTES, CONF_TOLERANCE, DEFAULT_MIN_COUNT, DEFAULT_MIN_SPAN_DAYS, DEFAULT_POLL_MINUTES,
                    DEFAULT_TOLERANCE_KG, DOMAIN)
from .repairs import apply_member_input, member_schema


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
                                                        CONF_TOLERANCE: DEFAULT_TOLERANCE_KG})
            errors[CONF_DEVICE_KEY] = "invalid_key"
        return self.async_show_form(
            step_id="key", errors=errors, description_placeholders={"address": self._address or ""},
            data_schema=vol.Schema({vol.Required(CONF_DEVICE_KEY): str, vol.Optional("name", default="Wyze 体重秤"): str}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return WyzeScaleOptionsFlow()


class WyzeScaleOptionsFlow(OptionsFlow):
    """Menu: general settings, edit a member (name / person / body data, or merge / send back to guest)."""

    def __init__(self) -> None:
        self._mid: str | None = None

    def _opts(self) -> dict:
        return {CONF_POLL_MINUTES: DEFAULT_POLL_MINUTES, CONF_TOLERANCE: DEFAULT_TOLERANCE_KG,
                CONF_MIN_COUNT: DEFAULT_MIN_COUNT, CONF_MIN_SPAN_DAYS: DEFAULT_MIN_SPAN_DAYS, **self.config_entry.options}

    def _coord(self):
        return getattr(self.config_entry, "runtime_data", None)

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        menu = ["settings"]
        if self._coord() and self._coord().active_members():
            menu.append("pick_member")
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_settings(self, user_input=None) -> ConfigFlowResult:
        o = self._opts()
        if user_input is not None:
            return self.async_create_entry(data={**o, **user_input})
        lang = o.get(CONF_LANGUAGE) or ("zh" if self.hass.config.language.startswith("zh") else "en")
        return self.async_show_form(step_id="settings", data_schema=vol.Schema({
            vol.Required(CONF_POLL_MINUTES, default=o[CONF_POLL_MINUTES]): vol.All(int, vol.Range(min=5, max=1440)),
            vol.Required(CONF_TOLERANCE, default=o[CONF_TOLERANCE]): vol.All(vol.Coerce(float), vol.Range(min=0.5, max=20)),
            vol.Required(CONF_MIN_COUNT, default=o[CONF_MIN_COUNT]): vol.All(int, vol.Range(min=2, max=100)),
            vol.Required(CONF_MIN_SPAN_DAYS, default=o[CONF_MIN_SPAN_DAYS]): vol.All(vol.Coerce(float), vol.Range(min=0, max=60)),
            vol.Required(CONF_LANGUAGE, default=lang): vol.In({"zh": "中文", "en": "English"}),
        }))

    async def async_step_pick_member(self, user_input=None) -> ConfigFlowResult:
        coord = self._coord()
        if user_input is not None:
            self._mid = user_input["member"]
            return await self.async_step_member()
        opts = {m["id"]: f"{coord.member_label(m['id'])} ({coord.member_overview(m)['latest']})" for m in coord.active_members()}
        return self.async_show_form(step_id="pick_member", data_schema=vol.Schema({vol.Required("member"): vol.In(opts)}))

    async def async_step_member(self, user_input=None) -> ConfigFlowResult:
        coord = self._coord()
        m = coord.member(self._mid)
        if user_input is not None and "action" in user_input:
            apply_member_input(coord, self._mid, user_input)
            return self.async_create_entry(data=self._opts())
        ov = coord.member_overview(m)
        return self.async_show_form(step_id="member", data_schema=member_schema(coord, m, with_action=True),
                                    description_placeholders={"label": coord.member_label(m["id"]),
                                                              **{k: str(v) for k, v in ov.items()}})
