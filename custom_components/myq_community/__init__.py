"""Support for myQ Community gates and doors."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError

from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN, SERVICE_GET_HISTORY
from .coordinator import MyQCommunityCoordinator
from .myqcommunity import MyQError

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.LOCK,
    Platform.BUTTON,
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.IMAGE,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up myQ Community from a config entry."""
    coordinator = MyQCommunityCoordinator(hass, entry)
    try:
        await coordinator.async_setup()
    except Exception as err:  # noqa: BLE001
        _LOGGER.error("Error setting up myQ Community: %s", err)
        raise

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    if not hass.services.has_service(DOMAIN, SERVICE_GET_HISTORY):

        async def _handle_get_history(call: ServiceCall) -> dict[str, Any]:
            return await _async_get_history(hass, call)

        hass.services.async_register(
            DOMAIN,
            SERVICE_GET_HISTORY,
            _handle_get_history,
            supports_response=SupportsResponse.ONLY,
        )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_get_history(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Return the access history (the app's History screen), newest first.

    Response: ``{"events": [...]}`` with ``id``, ``event``, ``device_name``,
    ``serial_number``, ``timestamp``, ``video_url``, ``thumbnail_url``,
    ``community_id``, ``community_name`` per event. Uses the coordinator's
    cached history (refreshed every poll) and falls back to a live fetch.
    """
    limit = min(max(int(call.data.get("limit", 50)), 1), 500)
    community_id = call.data.get("community_id")
    events: list[dict[str, Any]] = []
    for coordinator in list(hass.data.get(DOMAIN, {}).values()):
        if not isinstance(coordinator, MyQCommunityCoordinator):
            continue
        for community in coordinator.communities:
            if community_id and community.id != community_id:
                continue
            history = coordinator.history_by_community.get(community.id)
            if history is None:
                try:
                    history = await coordinator.client.history(community.id, limit=limit)
                except MyQError as err:
                    raise HomeAssistantError(
                        f"history failed for community {community.name}: {err}"
                    ) from err
            for e in history:
                events.append(
                    {
                        "id": e.id,
                        "event": e.event,
                        "device_name": e.device_name,
                        "serial_number": e.serial_number,
                        "timestamp": e.timestamp,
                        "video_url": e.video_url,
                        "thumbnail_url": e.thumbnail_url,
                        "community_id": community.id,
                        "community_name": community.name,
                    }
                )
    events.sort(key=lambda e: e["timestamp"], reverse=True)
    return {"events": events[:limit]}


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a myQ Community config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: MyQCommunityCoordinator = hass.data[DOMAIN][entry.entry_id]
        await coordinator.async_shutdown()
        hass.data[DOMAIN].pop(entry.entry_id)
        if not hass.data[DOMAIN] and hass.services.has_service(DOMAIN, SERVICE_GET_HISTORY):
            hass.services.async_remove(DOMAIN, SERVICE_GET_HISTORY)
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when its options change.

    Token rotations also go through ``async_update_entry`` (data change) —
    those must NOT reload: a reload mid-poll closes the HTTP client while the
    coordinator is still using it ("client has been closed").
    """
    coordinator: MyQCommunityCoordinator = hass.data[DOMAIN][entry.entry_id]
    if entry.options != coordinator.options_snapshot:
        await hass.config_entries.async_reload(entry.entry_id)


def get_scan_interval(entry: ConfigEntry) -> int:
    """Return the configured scan interval in seconds."""
    return entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)


