"""Repair flow 'New household members found': name each automatically discovered member (or merge / ignore it)."""
from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

ACTION_NAME, ACTION_GUEST = "name", "guest"


def member_schema(coord, m: dict | None, *, with_action: bool) -> vol.Schema:
    others = [x for x in coord.active_members() if m is None or x["id"] != m["id"]]
    fields: dict = {}
    if with_action:
        opts = [{"value": ACTION_NAME, "label": "name"}, {"value": ACTION_GUEST, "label": "guest"}]
        opts += [{"value": f"merge:{x['id']}", "label": f"= {coord.member_label(x['id'])}"} for x in others]
        fields[vol.Required("action", default=ACTION_NAME)] = selector.SelectSelector(
            selector.SelectSelectorConfig(options=opts, translation_key="member_action", mode=selector.SelectSelectorMode.LIST))
    m = m or {}
    fields[vol.Optional("name", description={"suggested_value": m.get("name")})] = str
    fields[vol.Optional("person", description={"suggested_value": m.get("person")})] = selector.EntitySelector(
        selector.EntitySelectorConfig(domain="person"))
    fields[vol.Optional("height_cm", description={"suggested_value": m.get("height_cm")})] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=40, max=230, step=1, unit_of_measurement="cm", mode=selector.NumberSelectorMode.BOX))
    fields[vol.Optional("age", description={"suggested_value": m.get("age")})] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=1, max=120, step=1, mode=selector.NumberSelectorMode.BOX))
    fields[vol.Optional("sex", description={"suggested_value": m.get("sex")})] = selector.SelectSelector(
        selector.SelectSelectorConfig(options=["female", "male"], translation_key="sex"))
    return vol.Schema(fields)


def apply_member_input(coord, mid: str, data: dict[str, Any]) -> None:
    action = data.get("action", ACTION_NAME)
    if action == ACTION_GUEST:
        coord.ignore_member(mid)
    elif action.startswith("merge:"):
        coord.merge_members(mid, action.split(":", 1)[1])
    else:
        coord.update_member(mid, **{k: data.get(k) for k in ("name", "person", "height_cm", "age", "sex")})


class NewMembersFlow(RepairsFlow):
    def __init__(self, entry_id: str) -> None:
        self._entry_id = entry_id
        self._queue: list[str] | None = None

    def _coord(self):
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        return entry.runtime_data if entry and hasattr(entry, "runtime_data") else None

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        coord = self._coord()
        if coord is None:
            return self.async_abort(reason="not_loaded")
        self._queue = [m["id"] for m in coord.unnamed_members()]
        return await self.async_step_member()

    async def async_step_member(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        coord = self._coord()
        if user_input is not None and self._queue:
            mid = self._queue.pop(0)
            if user_input.get("action", ACTION_NAME) == ACTION_NAME and not user_input.get("name"):
                self._queue.insert(0, mid)
                return self._form(coord, errors={"name": "name_required"})
            apply_member_input(coord, mid, user_input)
        if not self._queue:
            return self.async_create_entry(data={})
        return self._form(coord)

    def _form(self, coord, errors: dict | None = None) -> FlowResult:
        m = coord.member(self._queue[0])
        ov = coord.member_overview(m)
        return self.async_show_form(
            step_id="member", data_schema=member_schema(coord, m, with_action=True), errors=errors or {},
            description_placeholders={"label": coord.member_label(m["id"]), "left": str(len(self._queue)), **{k: str(v) for k, v in ov.items()}})


async def async_create_fix_flow(hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None) -> RepairsFlow:
    return NewMembersFlow((data or {})["entry_id"])
