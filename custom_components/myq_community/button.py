"""Button platform for myQ Community."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MyQCommunityCoordinator
from .entity import MyQCommunityEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up an Open button per myQ Community device."""
    coordinator: MyQCommunityCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        MyQCommunityOpenButton(coordinator, entry, serial)
        for serial in coordinator.data
    )


class MyQCommunityOpenButton(MyQCommunityEntity, ButtonEntity):
    """A friendly one-tap Open button for a gate or door."""

    _attr_icon = "mdi:gate-open"
    _attr_name = "Open"

    async def async_press(self) -> None:
        """Open the gate, door, or lock."""
        await self.coordinator.async_unlock(self._serial)

