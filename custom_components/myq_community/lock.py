"""Lock platform for myQ Community."""
from __future__ import annotations

from homeassistant.components.lock import LockEntity
from homeassistant.components.lock.const import STATE_LOCKED, STATE_UNLOCKED
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MyQCommunityCoordinator
from .entity import MyQCommunityEntity

_LOCKED_STATES = {"locked", "closed", "secure"}
_UNLOCKED_STATES = {"unlocked", "open", "opened", "unsecure"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up myQ Community lock entities."""
    coordinator: MyQCommunityCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        MyQCommunityLock(coordinator, entry, serial)
        for serial in coordinator.data
    )


class MyQCommunityLock(MyQCommunityEntity, LockEntity):
    """A myQ Community gate, door, or smart lock.

    The myQ Community API only supports unlocking/opening; there is no
    remote lock/close action, so locking is reported but not offered.
    """

    _attr_icon = "mdi:gate"

    @property
    def is_locked(self) -> bool | None:
        """Best-effort lock state from the raw device payload."""
        device = self.device_obj
        if device is None:
            return None
        raw = getattr(device, "raw", {}) or {}
        for key in ("status", "state", "door_state", "lock_state"):
            value = str(raw.get(key, "")).strip().lower()
            if value in _LOCKED_STATES:
                return True
            if value in _UNLOCKED_STATES:
                return False
        return None

    @property
    def lock_state(self) -> str:
        """HA lock state."""
        is_locked = self.is_locked
        if is_locked is None:
            return STATE_UNKNOWN
        return STATE_LOCKED if is_locked else STATE_UNLOCKED

    async def async_lock(self, **kwargs) -> None:
        """Locking is not supported by the myQ Community API."""
        raise NotImplementedError(
            "The myQ Community API only supports opening/unlocking"
        )

    async def async_unlock(self, **kwargs) -> None:
        """Open/unlock the gate, door, or lock."""
        await self.coordinator.async_unlock(self._serial)
