"""'Sync now' button."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import WyzeScaleConfigEntry
from .sensor import ScaleEntity


async def async_setup_entry(hass: HomeAssistant, entry: WyzeScaleConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([SyncButton(entry.runtime_data)])


class SyncButton(ScaleEntity, ButtonEntity):
    _attr_translation_key = "sync_now"

    def __init__(self, coord) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.address}_sync_now"

    async def async_press(self) -> None:
        await self.coordinator.async_sync(force=True)
