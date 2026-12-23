"""Sensor platform for myQ Community: last access and community activity."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MyQCommunityCoordinator
from .entity import MyQCommunityEntity

_LOGGER = logging.getLogger(__name__)


def _parse_ts(ts: Any) -> datetime | None:
    """Parse an ISO-8601 or epoch timestamp from the myQ API."""
    if not ts:
        return None
    if isinstance(ts, (int, float)):
        try:
            return datetime.fromtimestamp(float(ts), tz=timezone.utc)
        except (ValueError, OverflowError, OSError):
            return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        # Try epoch seconds as a string.
        if str(ts).isdigit():
            try:
                return datetime.fromtimestamp(float(ts), tz=timezone.utc)
            except (ValueError, OverflowError, OSError):
                return None
    return None


def _event_matches(event: Any, serial: str, device_name: str) -> bool:
    """Match a history event to a device by serial number or device name."""
    ev_serial = str(getattr(event, "serial_number", "") or "").strip()
    ev_name = str(getattr(event, "device_name", "") or "").strip()
    if ev_serial and ev_serial == serial:
        return True
    if ev_name and device_name and ev_name.casefold() == device_name.casefold():
        return True
    return False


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
    entities.extend(
        MyQGuestPassesSensor(coordinator, entry, community.id, community.name)
        for community in coordinator.communities
    )
    entities.extend(
        MyQAnnouncementsSensor(coordinator, entry, community.id, community.name)
        for community in coordinator.communities
    )
    async_add_entities(entities)


class MyQLastAccessSensor(MyQCommunityEntity, SensorEntity):
    """Timestamp of the most recent access event at one device."""

    _attr_name = "Last access"
    _attr_icon = "mdi:clock-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def _all_events(self) -> list[Any]:
        events: list[Any] = []
        for community_events in self.coordinator.history_by_community.values():
            events.extend(community_events)
        return events

    def _newest_event(self) -> tuple[Any | None, datetime | None]:
        """Newest matching event and its parsed timestamp."""
        device_name = self.device_name
        newest = None
        newest_dt = None
        for event in self._all_events():
            if not _event_matches(event, self._serial, device_name):
                continue
            dt = _parse_ts(event.timestamp)
            if dt is None:
                continue
            if newest_dt is None or dt > newest_dt:
                newest_dt = dt
                newest = event
        return newest, newest_dt

    @property
    def native_value(self) -> datetime | None:
        """Newest history event timestamp for this device."""
        _newest, dt = self._newest_event()
        return dt

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Diagnostics and details of the most recent event at this device."""
        attrs = super().extra_state_attributes
        all_events = self._all_events()
        attrs["history_events_fetched"] = len(all_events)
        newest, _dt = self._newest_event()
        if newest is not None:
            attrs["last_event"] = newest.event
            attrs["last_event_time"] = newest.timestamp
            attrs["last_event_device"] = newest.device_name
            attrs["last_event_serial"] = newest.serial_number
            attrs["last_event_video_url"] = newest.video_url or None
            attrs["last_event_thumbnail_url"] = newest.thumbnail_url or None
        elif all_events:
            # Keep the most recent raw event for debugging mismatches.
            raw = all_events[0]
            attrs["debug_newest_event"] = {
                "event": raw.event,
                "device_name": raw.device_name,
                "serial_number": raw.serial_number,
                "timestamp": raw.timestamp,
                "video_url": raw.video_url,
                "thumbnail_url": raw.thumbnail_url,
            }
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

    @property
    def available(self) -> bool:
        """Available when the coordinator updated successfully."""
        return self.coordinator.last_update_success

    def _community_events(self) -> list[Any]:
        return self.coordinator.history_by_community.get(self._community_id, [])

    @property
    def native_value(self) -> int:
        """Access events in the last 24 hours."""
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        count = 0
        for event in self._community_events():
            dt = _parse_ts(event.timestamp)
            if dt is not None and dt >= cutoff:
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
                    "time": event.timestamp,
                    "event": event.event,
                    "device": event.device_name,
                    "serial_number": event.serial_number,
                    "video_url": event.video_url or None,
                    "thumbnail_url": event.thumbnail_url or None,
                }
                for event in events[:20]
            ],
        }


class MyQGuestPassesSensor(SensorEntity):
    """Guest passes for one community (the app's Guest Pass tab)."""

    _attr_icon = "mdi:ticket-account"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "active"

    def __init__(
        self,
        coordinator: MyQCommunityCoordinator,
        entry: ConfigEntry,
        community_id: str,
        community_name: str,
    ) -> None:
        """Initialize the guest passes sensor."""
        self.coordinator = coordinator
        self._community_id = community_id
        self._community_name = community_name
        self._attr_unique_id = f"{entry.entry_id}_{community_id}_guest_passes"
        self._attr_name = f"{community_name} guest passes"

    @property
    def available(self) -> bool:
        """Available when the coordinator updated successfully."""
        return self.coordinator.last_update_success

    def _data(self) -> dict[str, Any]:
        return self.coordinator.guest_passes_by_community.get(self._community_id, {})

    @property
    def native_value(self) -> int:
        """Number of active passes."""
        passes = self._data().get("passes", [])
        return sum(1 for p in passes if str(p.status).lower() == "active")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """All fetched passes plus community limits."""
        data = self._data()
        passes = data.get("passes", [])
        meta = data.get("meta", {})
        return {
            "community_id": self._community_id,
            "community": self._community_name,
            "total_fetched": len(passes),
            "max_events": meta.get("max_events"),
            "check_in_mode": (meta.get("check_in") or {}).get("mode"),
            "passes": [
                {
                    "id": p.id,
                    "name": p.event_name,
                    "type": p.type,
                    "status": p.status,
                    "url": p.url or None,
                    "guest_name": p.guest_name or None,
                    "guest_phone": p.guest_phone or None,
                    "entry_code": p.entry_code or None,
                    "access_points": p.access_points,
                    "recurrence": p.recurrence or None,
                    "host": p.host_name or None,
                }
                for p in passes
            ],
        }


class MyQAnnouncementsSensor(SensorEntity):
    """Community announcements (the app's Community tab)."""

    _attr_icon = "mdi:bullhorn"

    def __init__(
        self,
        coordinator: MyQCommunityCoordinator,
        entry: ConfigEntry,
        community_id: str,
        community_name: str,
    ) -> None:
        """Initialize the announcements sensor."""
        self.coordinator = coordinator
        self._community_id = community_id
        self._community_name = community_name
        self._attr_unique_id = f"{entry.entry_id}_{community_id}_announcements"
        self._attr_name = f"{community_name} announcements"

    @property
    def available(self) -> bool:
        """Available when the coordinator updated successfully."""
        return self.coordinator.last_update_success

    def _items(self) -> list[Any]:
        return self.coordinator.announcements_by_community.get(self._community_id, [])

    @property
    def native_value(self) -> int:
        """Number of announcements fetched."""
        return len(self._items())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Latest announcement plus the full list."""
        items = self._items()
        latest = items[0] if items else None
        return {
            "community_id": self._community_id,
            "community": self._community_name,
            "latest": (
                {
                    "id": latest.id,
                    "message": latest.message,
                    "author": latest.author,
                    "sent_date": latest.sent_date,
                    "to": latest.to,
                }
                if latest
                else None
            ),
            "announcements": [
                {
                    "id": a.id,
                    "message": a.message,
                    "author": a.author,
                    "to": a.to,
                    "sent_date": a.sent_date,
                    "target_type": a.target_type,
                }
                for a in items
            ],
        }
