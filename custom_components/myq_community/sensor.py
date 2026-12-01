"""Sensor platform for myQ Community: last access and community activity."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import MyQCommunityCoordinator
from .entity import MyQCommunityEntity


def _parse_ts(ts: str) -> datetime | None:
    """Parse an ISO-8601 timestamp from the myQ API."""
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up myQ Community sensors."""
    coordinator: MyQCommunityCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        MyQLastAccessSensor(coordinator, entry, serial)
        for serial in coordinator.data
    ]
    entities.extend(
        MyQCommunityActivitySensor(coordinator, entry, community.id, community.name)
        for community in coordinator.communities
    )
    async_add_entities(entities)


class MyQLastAccessSensor(MyQCommunityEntity, SensorEntity):
    """Timestamp of the most recent access event at one device."""

    _attr_name = "Last access"
    _attr_icon = "mdi:clock-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        """Newest history event timestamp for this device."""
        newest = None
        newest_dt = None
        for events in self.coordinator.history_by_community.values():
            for event in events:
                if event.serial_number != self._serial:
                    continue
                dt = _parse_ts(event.timestamp)
                if dt is not None and (newest_dt is None or dt > newest_dt):
                    newest_dt = dt
                    newest = event
        if newest is None:
            return None
        return newest_dt.replace(tzinfo=newest_dt.tzinfo or dt_util.UTC)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Details of the most recent event at this device."""
        attrs = super().extra_state_attributes
        newest = None
        newest_dt = None
        for events in self.coordinator.history_by_community.values():
            for event in events:
                if event.serial_number != self._serial:
                    continue
                dt = _parse_ts(event.timestamp)
                if newest is None or (dt is not None and dt > (newest_dt or dt)):
                    newest = event
                    newest_dt = dt
        if newest is not None:
            attrs["last_event"] = newest.event
            attrs["last_event_time"] = newest.timestamp
        return attrs


class MyQCommunityActivitySensor(SensorEntity):
    """Recent access activity for one community."""

    _attr_icon = "mdi:door-open"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "events/24h"

    def __init__(
        self,
        coordinator: MyQCommunityCoordinator,
        entry: ConfigEntry,
        community_id: str,
        community_name: str,
    ) -> None:
        """Initialize the activity sensor."""
        self.coordinator = coordinator
        self._community_id = community_id
        self._community_name = community_name
        self._attr_unique_id = f"{entry.entry_id}_{community_id}_activity"
        self._attr_name = f"{community_name} activity"
        self._attr_device_info = None  # account-level, not device-bound

    @property
    def available(self) -> bool:
        """Available when the coordinator updated successfully."""
        return self.coordinator.last_update_success

    def _community_events(self) -> list[Any]:
        return self.coordinator.history_by_community.get(self._community_id, [])

    @property
    def native_value(self) -> int:
        """Access events in the last 24 hours."""
        cutoff = dt_util.utcnow() - timedelta(hours=24)
        count = 0
        for event in self._community_events():
            dt = _parse_ts(event.timestamp)
            if dt is not None and dt.replace(tzinfo=dt.tzinfo or dt_util.UTC) >= cutoff:
                count += 1
        return count

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Summary of the most recent events."""
        events = self._community_events()
        return {
            "community_id": self._community_id,
            "community": self._community_name,
            "total_fetched": len(events),
            "recent": [
                {
                    "time": ev.timestamp,
                    "event": ev.event,
                    "device": ev.device_name,
                    "serial_number": ev.serial_number,
                }
                for ev in events[:10]
            ],
        }
