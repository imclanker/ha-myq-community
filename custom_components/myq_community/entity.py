"""Shared entity helpers for myQ Community."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MyQCommunityCoordinator


class MyQCommunityEntity(CoordinatorEntity[MyQCommunityCoordinator]):
    """Base entity backed by the myQ Community coordinator."""

    def __init__(
        self,
        coordinator: MyQCommunityCoordinator,
        entry: ConfigEntry,
        serial_number: str,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._serial = serial_number
        self._attr_unique_id = serial_number
        self._entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial_number)},
            name=self.device_name,
            manufacturer="Chamberlain Group",
            model=self.device_type or "myQ Community device",
        )

    @property
    def device_data(self) -> dict:
        """Coordinator record for this device."""
        return self.coordinator.data.get(self._serial, {})

    @property
    def device_obj(self):
        """The client library Device object."""
        return self.device_data.get("device")

    @property
    def device_name(self) -> str:
        """Friendly device name, falling back to the serial."""
        device = self.device_obj
        return getattr(device, "name", None) or self._serial

    @property
    def device_type(self) -> str | None:
        """Device type, e.g. access_panel_door."""
        device = self.device_obj
        return getattr(device, "type", None) or getattr(device, "raw", {}).get(
            "device_type"
        )

    @property
    def available(self) -> bool:
        """Device is available when the coordinator updated and it is online."""
        if not self.coordinator.last_update_success:
            return False
        device = self.device_obj
        if device is None:
            return False
        return bool(getattr(device, "online", True))

    @property
    def extra_state_attributes(self) -> dict:
        """Expose community and raw metadata."""
        data = self.device_data
        device = self.device_obj
        attrs = {
            "community": data.get("community_name"),
            "serial_number": self._serial,
        }
        if device is not None:
            attrs["device_type"] = getattr(device, "type", None)
            attrs["device_family"] = getattr(device, "family", None)
        return attrs
