"""Config flow for myQ Community."""
from __future__ import annotations

import logging
from typing import Any

import myqcommunity
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from myqcommunity import AuthSession, MyQOtpError, Token

from .const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

# Auth failures resolve to a re-auth prompt; everything else to a retry.
_AUTH_ERRORS = tuple(
    exc
    for exc in (
        getattr(myqcommunity, "MyQAuthError", None),
        getattr(myqcommunity, "MyQLoginError", None),
    )
    if isinstance(exc, type)
)


class MyQCommunityConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the myQ Community config flow."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._auth: AuthSession | None = None
        self._pending: Any = None  # PendingMfa between steps
        self._email: str = ""
        self._existing_entry: ConfigEntry | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Ask for credentials and start the login."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._email = user_input[CONF_EMAIL]
            auth = AuthSession()
            try:
                result = await auth.start_login(
                    user_input[CONF_EMAIL], user_input[CONF_PASSWORD]
                )
            except MyQOtpError as err:  # pragma: no cover - defensive
                errors["base"] = "cannot_connect"
                _LOGGER.debug("OTP error during start_login: %s", err)
            except _AUTH_ERRORS:  # type: ignore[misc]
                errors["base"] = "invalid_auth"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error contacting myQ Community")
                errors["base"] = "cannot_connect"
            else:
                if isinstance(result, Token):
                    return self._finish(result)
                self._auth = auth
                self._pending = result
                return await self.async_step_mfa()

        schema = vol.Schema(
            {
                vol.Required(CONF_EMAIL, default=self._email or ""): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_mfa(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Ask for the one-time code sent by SMS or email."""
        errors: dict[str, str] = {}
        description_placeholders = {"destination": self._mfa_destination()}
        if user_input is not None:
            assert self._auth is not None and self._pending is not None
            try:
                token = await self._auth.finish_login(
                    self._pending, user_input["code"]
                )
            except MyQOtpError:
                errors["base"] = "invalid_code"
            except _AUTH_ERRORS:  # type: ignore[misc]
                errors["base"] = "invalid_auth"
                self._pending = None
                return await self.async_step_user()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error finishing myQ login")
                errors["base"] = "cannot_connect"
            else:
                return self._finish(token)

        schema = vol.Schema({vol.Required("code"): str})
        return self.async_show_form(
            step_id="mfa",
            data_schema=schema,
            errors=errors,
            description_placeholders=description_placeholders,
        )

    def _mfa_destination(self) -> str:
        """Describe where the OTP was sent, if known."""
        pending = self._pending
        for attr in ("masked_phone", "masked_email", "phone", "email"):
            value = getattr(pending, attr, None)
            if value:
                return str(value)
        return "your phone or email"

    def _finish(self, token: Token) -> FlowResult:
        """Store the token and create (or update) the entry."""
        data = {CONF_EMAIL: self._email, "token": token.to_dict()}
        if self._existing_entry is not None:
            self.hass.config_entries.async_update_entry(
                self._existing_entry, data=data
            )
            return self.async_abort(reason="reauth_successful")
        return self.async_create_entry(title=f"myQ Community ({self._email})", data=data)

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> FlowResult:
        """Start re-authentication when the refresh token stops working."""
        self._existing_entry = self._get_reauth_entry()
        self._email = entry_data.get(CONF_EMAIL, "")
        return await self.async_step_user()

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> MyQCommunityOptionsFlow:
        """Get the options flow."""
        return MyQCommunityOptionsFlow(config_entry)


class MyQCommunityOptionsFlow(config_entries.OptionsFlow):
    """Options flow to adjust the polling interval."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        """Initialize the options flow."""
        self.config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=current): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

