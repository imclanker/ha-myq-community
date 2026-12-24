"""DataUpdateCoordinator for the myQ Community integration."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN, EVENT_MYQ_ACCESS
from .myqcommunity import MyQAuthError, MyQCommunity, MyQError, MyQRequestError

_LOGGER = logging.getLogger(__name__)

# How many history events to fetch per community on each poll.
HISTORY_FETCH_LIMIT = 100


class MyQCommunityCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Coordinator that polls myQ Community devices, issues commands, and
    tracks access history.

    Data maps serial number -> {"device", "community_id", "community_name"}.
    Access history is exposed via ``communities`` and ``history_events``
    (newest first) and each newly seen event is fired on the HA event bus as
    ``myq_community_access``.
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
        # Snapshot of the options this coordinator was built with, so the
        # update listener can tell option changes (reload) from data changes
        # (token rotation — no reload).
        self.options_snapshot = dict(entry.options)
        self._client: MyQCommunity | None = None
        self.communities: list[Any] = []
        # Flattened history, newest first: community_id -> events list.
        self.history_by_community: dict[str, list[Any]] = {}
        # Guest passes and announcements: community_id -> data.
        self.guest_passes_by_community: dict[str, dict[str, Any]] = {}
        self.announcements_by_community: dict[str, list[Any]] = {}
        self._seen_event_ids: set[str] = set()

    @property
    def client(self) -> MyQCommunity:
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
        refresh_token = token_data.get("refresh_token")
        if not refresh_token:
            raise ConfigEntryAuthFailed("No refresh token stored")
        self._client = await MyQCommunity.from_refresh_token(
            refresh_token,
            on_token_refresh=self._async_save_token,
        )
        await self.async_config_entry_first_refresh()

    async def async_shutdown(self) -> None:
        """Stop the refresh job, then close the client session."""
        # Cancel the scheduled refresh first, otherwise a poll can fire after
        # the HTTP client is closed ("Cannot send a request, as the client has
        # been closed").
        await super().async_shutdown()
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
        """Poll communities, devices, and access history."""
        try:
            devices: dict[str, dict[str, Any]] = {}
            communities = []
            history_by_community: dict[str, list[Any]] = {}
            guest_passes_by_community: dict[str, dict[str, Any]] = {}
            announcements_by_community: dict[str, list[Any]] = {}
            for community in await self.client.communities():
                communities.append(community)
                for device in await self.client.locks(community.id):
                    devices[device.serial_number] = {
                        "device": device,
                        "community_id": community.id,
                        "community_name": community.name,
                    }
                history = await self.client.history(
                    community.id, limit=HISTORY_FETCH_LIMIT
                )
                history_by_community[community.id] = history
                self._async_fire_new_events(community, history)
                # Guest passes + announcements are best-effort: a community
                # without those features (or a transient error) must not break
                # the whole poll.
                try:
                    guest_passes_by_community[community.id] = (
                        await self.client.guest_passes(community.id)
                    )
                except MyQError as err:
                    _LOGGER.debug(
                        "guest passes unavailable for %s: %s", community.name, err
                    )
                try:
                    announcements_by_community[community.id] = (
                        await self.client.announcements(community.id)
                    )
                except MyQError as err:
                    _LOGGER.debug(
                        "announcements unavailable for %s: %s", community.name, err
                    )
            self.communities = communities
            self.history_by_community = history_by_community
            self.guest_passes_by_community = guest_passes_by_community
            self.announcements_by_community = announcements_by_community
            return devices
        except MyQAuthError as err:
            raise ConfigEntryAuthFailed from err
        except MyQRequestError as err:
            raise UpdateFailed(f"Error communicating with myQ Community: {err}") from err
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"Unexpected error: {err}") from err

    def _async_fire_new_events(self, community: Any, history: list[Any]) -> None:
        """Fire an HA event for every history entry not seen before."""
        new_events = [
            ev for ev in history if ev.id and ev.id not in self._seen_event_ids
        ]
        if not new_events:
            return
        for event in reversed(new_events):  # oldest first, in order
            self.hass.bus.async_fire(
                EVENT_MYQ_ACCESS,
                {
                    "event": event.event,
                    "device_name": event.device_name,
                    "serial_number": event.serial_number,
                    "timestamp": event.timestamp,
                    "video_url": event.video_url,
                    "thumbnail_url": event.thumbnail_url,
                    "community_id": community.id,
                    "community_name": community.name,
                },
            )
        self._seen_event_ids.update(ev.id for ev in new_events)
        # Keep the seen-id set bounded: it is fine to re-announce events that
        # have already scrolled out of the fetched window.
        if len(self._seen_event_ids) > HISTORY_FETCH_LIMIT * 4:
            current_ids = {ev.id for ev in history}
            self._seen_event_ids &= current_ids

    async def async_unlock(self, serial_number: str) -> None:
        """Unlock/open a device. The client routes by device family."""
        entry = self.data.get(serial_number)
        if entry is None:
            raise HomeAssistantError(
                f"Device {serial_number} is no longer present in your myQ Community account"
            )
        try:
            await self.client.unlock(entry["community_id"], entry["device"])
        except MyQAuthError as err:
            raise ConfigEntryAuthFailed from err
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(f"Failed to open device: {err}") from err
        # Refresh soon so the UI reflects the action.
        await self.async_request_refresh()
