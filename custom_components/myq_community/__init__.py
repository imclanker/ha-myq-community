"""Support for myQ Community gates and doors."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN
from .coordinator import MyQCommunityCoordinator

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
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a myQ Community config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: MyQCommunityCoordinator = hass.data[DOMAIN][entry.entry_id]
        await coordinator.async_shutdown()
        hass.data[DOMAIN].pop(entry.entry_id)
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


