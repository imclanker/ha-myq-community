"""Image platform for myQ Community: latest camera snapshot per device."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MyQCommunityCoordinator
from .entity import MyQCommunityEntity
from .myqcommunity import MyQAuthError, MyQRequestError
from .sensor import _event_matches, _parse_ts

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one snapshot image entity per myQ Community device."""
    coordinator: MyQCommunityCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        MyQCommunitySnapshotImage(coordinator, entry, hass, serial)
        for serial in coordinator.data
    )


class MyQCommunitySnapshotImage(MyQCommunityEntity, ImageEntity):
    """Latest camera snapshot (thumbnail) of a device's most recent access event.

    The thumbnail URL comes from the newest history event for this device
    (matched by serial number or device name, like the Last access sensor).
    Devices without a camera simply have no snapshot.
    """

    _attr_name = "Snapshot"
    _attr_content_type = "image/jpeg"

    def __init__(
        self,
        coordinator: MyQCommunityCoordinator,
        entry: ConfigEntry,
        hass: HomeAssistant,
        serial_number: str,
    ) -> None:
        """Initialize the snapshot image entity."""
        super().__init__(coordinator, entry, serial_number)
        # ImageEntity needs hass for its HTTP client; call it explicitly because
        # the cooperative super() chain stops at BaseCoordinatorEntity.
        ImageEntity.__init__(self, hass)

    def _newest_event(self) -> tuple[Any | None, datetime | None]:
        """Newest history event for this device and its parsed timestamp."""
        device_name = self.device_name
        newest = None
        newest_dt = None
        for community_events in self.coordinator.history_by_community.values():
            for event in community_events:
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
    def content_type(self) -> str:
        """Image content type (plain property to shadow the cached base one)."""
        return self._attr_content_type

    @property
    def image_last_updated(self) -> datetime | None:
        """When the shown snapshot was taken; drives the entity state/caching."""
        _event, dt = self._newest_event()
        return dt

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the clip/still URLs and time of the newest event."""
        attrs = super().extra_state_attributes
        event, _dt = self._newest_event()
        if event is not None:
            attrs["last_event_time"] = event.timestamp
            attrs["thumbnail_url"] = event.thumbnail_url or None
            attrs["video_url"] = event.video_url or None
        return attrs

    async def async_image(self) -> bytes | None:
        """Fetch the thumbnail of the newest access event via the myQ client.

        Media URLs go through the client so the Bearer token is attached and
        relative paths resolve against the history host.
        """
        event, _dt = self._newest_event()
        url = (event.thumbnail_url if event is not None else "") or ""
        if not url:
            return None
        try:
            content, ctype = await self.coordinator.client.fetch_media(url)
        except MyQAuthError as err:
            _LOGGER.debug("Snapshot auth failed for %s: %s", self._serial, err)
            return None
        except MyQRequestError as err:
            _LOGGER.debug("Snapshot fetch failed for %s: %s", self._serial, err)
            return None
        if ctype and ctype.startswith("image/"):
            self._attr_content_type = ctype
        return content
