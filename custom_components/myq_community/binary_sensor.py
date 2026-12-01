"""Binary sensor platform for myQ Community."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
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
    """Set up an online binary sensor per myQ Community device."""
    coordinator: MyQCommunityCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        MyQCommunityOnlineSensor(coordinator, entry, serial)
        for serial in coordinator.data
    )


class MyQCommunityOnlineSensor(MyQCommunityEntity, BinarySensorEntity):
    """Reports whether a myQ Community device is online."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_name = "Online"

    @property
    def is_on(self) -> bool:
        """Device is on when it reports online."""
        device = self.device_obj
        return bool(getattr(device, "online", False))

