"""Support for myQ Community gates and doors."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    SERVICE_CREATE_GUEST_PASS,
    SERVICE_DELETE_GUEST_PASS,
    SERVICE_GET_HISTORY,
)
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

    if not hass.services.has_service(DOMAIN, SERVICE_CREATE_GUEST_PASS):

        async def _handle_create_guest_pass(call: ServiceCall) -> dict[str, Any]:
            return await _async_create_guest_pass(hass, call)

        hass.services.async_register(
            DOMAIN,
            SERVICE_CREATE_GUEST_PASS,
            _handle_create_guest_pass,
            supports_response=SupportsResponse.ONLY,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_DELETE_GUEST_PASS):

        async def _handle_delete_guest_pass(call: ServiceCall) -> dict[str, Any]:
            return await _async_delete_guest_pass(hass, call)

        hass.services.async_register(
            DOMAIN,
            SERVICE_DELETE_GUEST_PASS,
            _handle_delete_guest_pass,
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


def _get_coordinator(hass: HomeAssistant, community_id: str | None) -> MyQCommunityCoordinator:
    """Return the coordinator that owns ``community_id`` (or the first one)."""
    for coordinator in hass.data.get(DOMAIN, {}).values():
        if not isinstance(coordinator, MyQCommunityCoordinator):
            continue
        if community_id is None:
            return coordinator
        if any(c.id == community_id for c in coordinator.communities):
            return coordinator
    raise HomeAssistantError(
        f"No myQ Community community{' with id ' + community_id if community_id else ''} found"
    )


async def _async_create_guest_pass(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Service handler: create a guest pass (the app's Guest Pass tab)."""
    coordinator = _get_coordinator(hass, call.data.get("community_id"))
    community_id = call.data.get("community_id") or coordinator.communities[0].id
    try:
        pass_obj = await coordinator.client.create_guest_pass(
            community_id,
            pass_name=call.data["pass_name"],
            pass_type=call.data.get("pass_type", "temp"),
            guest_name=call.data["guest_name"],
            phone=call.data.get("phone"),
            entry_code=call.data.get("entry_code"),
            business_name=call.data.get("business_name"),
            access_points=call.data.get("access_points"),
            recurrence=call.data.get("recurrence"),
        )
    except MyQError as err:
        raise HomeAssistantError(f"create_guest_pass failed: {err}") from err
    await coordinator.async_request_refresh()
    return {
        "pass": {
            "id": pass_obj.id,
            "name": pass_obj.event_name,
            "type": pass_obj.type,
            "status": pass_obj.status,
            "url": pass_obj.url or None,
            "entry_code": pass_obj.entry_code or None,
            "guest_name": pass_obj.guest_name or None,
        }
    }


async def _async_delete_guest_pass(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Service handler: delete a guest pass by id."""
    coordinator = _get_coordinator(hass, call.data.get("community_id"))
    community_id = call.data.get("community_id") or coordinator.communities[0].id
    try:
        ok = await coordinator.client.delete_guest_pass(community_id, call.data["pass_id"])
    except MyQError as err:
        raise HomeAssistantError(f"delete_guest_pass failed: {err}") from err
    if not ok:
        raise HomeAssistantError(f"delete_guest_pass: pass {call.data['pass_id']} not deleted")
    await coordinator.async_request_refresh()
    return {"deleted": call.data["pass_id"], "ok": True}


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a myQ Community config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: MyQCommunityCoordinator = hass.data[DOMAIN][entry.entry_id]
        await coordinator.async_shutdown()
        hass.data[DOMAIN].pop(entry.entry_id)
        if not hass.data[DOMAIN]:
            for svc in (SERVICE_GET_HISTORY, SERVICE_CREATE_GUEST_PASS, SERVICE_DELETE_GUEST_PASS):
                if hass.services.has_service(DOMAIN, svc):
                    hass.services.async_remove(DOMAIN, svc)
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


