"""DataUpdateCoordinator for the myQ Community integration."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import myqcommunity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

# The client library's exception names. Resolve dynamically so the
# integration keeps working even if a name differs between releases.
_AUTH_ERRORS = tuple(
    exc
    for exc in (
        getattr(myqcommunity, "MyQAuthError", None),
        getattr(myqcommunity, "MyQLoginError", None),
    )
    if isinstance(exc, type)
)
_REQUEST_ERRORS = tuple(
    exc
    for exc in (getattr(myqcommunity, "MyQRequestError", None),)
    if isinstance(exc, type)
)


class MyQCommunityCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Coordinator that polls myQ Community devices and issues commands.

    Data maps serial number -> {"device", "community_id", "community_name"}.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.entry = entry
        self._client: myqcommunity.MyQCommunity | None = None

    @property
    def client(self) -> myqcommunity.MyQCommunity:
        """Return the active client (must be set up first)."""
        assert self._client is not None
        return self._client

    @property
    def email(self) -> str:
        """Account email, best effort (used in re-auth UI)."""
        return self.entry.data.get(CONF_EMAIL, "")

    async def async_setup(self) -> None:
        """Create the client from the stored refresh token."""
        token_data = self.entry.data["token"]
        refresh_token = token_data.get("refresh_token") or token_data.get(
            "refreshToken"
        )
        if not refresh_token:
            raise ConfigEntryAuthFailed("No refresh token stored")
        self._client = await myqcommunity.MyQCommunity.from_refresh_token(
            refresh_token,
            on_token_refresh=self._async_save_token,
        )
        await self.async_config_entry_first_refresh()

    async def async_shutdown(self) -> None:
        """Close the client session."""
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception:  # noqa: BLE001
                pass
            self._client = None

    async def _async_save_token(self, token: Any) -> None:
        """Persist rotated refresh tokens so the next restart is headless."""
        try:
            data = {**self.entry.data, "token": token.to_dict()}
            self.hass.config_entries.async_update_entry(self.entry, data=data)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Could not persist refreshed myQ Community token")

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        """Poll communities and devices."""
        try:
            devices: dict[str, dict[str, Any]] = {}
            for community in await self.client.communities():
                for device in await self.client.locks(community.id):
                    devices[device.serial_number] = {
                        "device": device,
                        "community_id": community.id,
                        "community_name": community.name,
                    }
            return devices
        except _AUTH_ERRORS as err:  # type: ignore[misc]
            raise ConfigEntryAuthFailed from err
        except _REQUEST_ERRORS as err:  # type: ignore[misc]
            raise UpdateFailed(f"Error communicating with myQ Community: {err}") from err
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"Unexpected error: {err}") from err

    async def async_unlock(self, serial_number: str) -> None:
        """Unlock/open a device. The client routes by device family."""
        entry = self.data.get(serial_number)
        if entry is None:
            raise HomeAssistantError(
                f"Device {serial_number} is no longer present in your myQ Community account"
            )
        try:
            await self.client.unlock(entry["community_id"], entry["device"])
        except _AUTH_ERRORS as err:  # type: ignore[misc]
            raise ConfigEntryAuthFailed from err
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(f"Failed to open device: {err}") from err
        # Refresh soon so the UI reflects the action.
        await self.async_request_refresh()

