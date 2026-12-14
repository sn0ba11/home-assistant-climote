"""Async client for the Climote remote heating web service.

The Climote web interface is undocumented; this client mirrors the requests
the browser UI performs. Nothing in this module may ever log credentials,
cookies, tokens or raw responses.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import aiohttp
from bs4 import BeautifulSoup

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://climote.climote.ie"
LOGIN_URL = f"{BASE_URL}/manager/login"
LOGOUT_URL = f"{BASE_URL}/manager/logout"
STATUS_URL = f"{BASE_URL}/manager/get-status"
STATUS_FORCE_URL = f"{STATUS_URL}?force=1"
STATUS_CACHED_URL = f"{STATUS_URL}?force=0"
STATUS_RESPONSE_URL = f"{BASE_URL}/manager/waiting-get-status-response"
BOOST_URL = f"{BASE_URL}/manager/boost"
SET_TEMP_URL = f"{BASE_URL}/manager/temperature"
GET_SCHEDULE_URL = f"{BASE_URL}/manager/get-heating-schedule?heatingScheduleId="

TOKEN_FIELD = "cs_token_rf"
SCHEDULE_ID_RE = re.compile(r"/manager/edit-heating-schedule\?heatingScheduleId=(\d+)")
ZONE_KEY_RE = re.compile(r"^zone(\d+)$")

# Per-request timeouts. Status polling has its own overall deadline because
# a forced refresh is relayed to the device over SMS and takes minutes.
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30, connect=10)
STATUS_POLL_INTERVAL = 10.0
STATUS_POLL_TIMEOUT = 120.0


class ClimoteError(Exception):
    """Base error for the Climote client."""


class ClimoteConnectionError(ClimoteError):
    """Could not reach the Climote service."""


class ClimoteTimeoutError(ClimoteConnectionError):
    """The Climote service or device did not respond in time."""


class ClimoteAuthError(ClimoteError):
    """The Climote service rejected the credentials."""


class ClimoteResponseError(ClimoteError):
    """The Climote service returned an unexpected or malformed response."""


@dataclass(frozen=True)
class ClimoteZoneStatus:
    """Parsed status of a single heating zone."""

    zone_id: int
    name: str
    current_temperature: float | None
    target_temperature: float | None
    boosted: bool
    burner_on: bool
    boost_minutes_remaining: int | None


@dataclass(frozen=True)
class ClimoteStatus:
    """Parsed status of the Climote hub."""

    zones: dict[int, ClimoteZoneStatus]
    updated_at: str | None
    unit_time: str | None
    fetched_at: datetime


def _parse_temperature(value: Any) -> float | None:
    """Return a temperature, or None for Climote's various 'unknown' markers.

    Climote reports "--", false, null or 0 when a zone has no reading
    (e.g. hot water zones); 0 is treated as unknown rather than 0 degrees C.
    """
    if value in (None, False, "", "--", "null"):
        return None
    try:
        temperature = float(value)
    except (TypeError, ValueError):
        return None
    return None if temperature == 0 else temperature


def _parse_minutes(value: Any) -> int | None:
    """Return a minutes value, or None when absent/unparsable."""
    if value in (None, False, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _boost_active(value: Any) -> bool:
    """Interpret the live portal's numeric boost field, including '00'."""
    return value is not None and bool(re.search(r"[1-9]", str(value)))


def parse_status_payload(
    payload: Any, zone_names: dict[int, str], fetched_at: datetime
) -> ClimoteStatus:
    """Convert the raw get-status JSON payload into a ClimoteStatus."""
    if not isinstance(payload, dict):
        raise ClimoteResponseError(
            f"Status response was JSON {type(payload).__name__}, not an object"
        )

    zones: dict[int, ClimoteZoneStatus] = {}
    for key, zone_data in payload.items():
        match = ZONE_KEY_RE.match(key)
        if not match or not isinstance(zone_data, dict):
            continue
        zone_id = int(match.group(1))
        zones[zone_id] = ClimoteZoneStatus(
            zone_id=zone_id,
            name=zone_names.get(zone_id, f"Zone {zone_id}"),
            current_temperature=_parse_temperature(zone_data.get("temperature")),
            target_temperature=_parse_temperature(zone_data.get("thermostat")),
            # Older manager responses use status=5; the live portal may
            # instead report a numeric boost field (00 means inactive).
            boosted=(
                str(zone_data["status"]) == "5"
                if "status" in zone_data
                else _boost_active(zone_data.get("boost"))
            ),
            burner_on=str(zone_data.get("burner")) == "1",
            boost_minutes_remaining=_parse_minutes(zone_data.get("timeRemaining")),
        )

    if not zones:
        raise ClimoteResponseError("Status response contained no zone data")

    updated_at = payload.get("updated_at")
    unit_time = payload.get("unit_time")
    return ClimoteStatus(
        zones=zones,
        updated_at=updated_at if isinstance(updated_at, str) else None,
        unit_time=unit_time if isinstance(unit_time, str) else None,
        fetched_at=fetched_at,
    )


def parse_status_response(
    text: str, zone_names: dict[int, str], fetched_at: datetime
) -> ClimoteStatus:
    """Decode the portal's normal, double-encoded or unavailable response."""
    if text.strip() == "0":
        raise ClimoteResponseError("No cached status available")
    try:
        payload = json.loads(text)
        if isinstance(payload, str):
            payload = json.loads(payload)
    except json.JSONDecodeError as err:
        raise ClimoteResponseError("Status response was not valid JSON") from err
    return parse_status_payload(payload, zone_names, fetched_at)


class ClimoteClient:
    """Client for one Climote device account.

    Each instance must be given its own aiohttp session (with its own cookie
    jar): the Climote session is cookie based, so sharing a jar between two
    accounts would mix their logins.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        climote_id: str,
        username: str,
        password: str,
        *,
        poll_interval: float = STATUS_POLL_INTERVAL,
        poll_timeout: float = STATUS_POLL_TIMEOUT,
    ) -> None:
        """Initialise the client."""
        self._session = session
        self.climote_id = climote_id
        # NOTE: Climote's login form field names do not match their contents.
        # The form's "username" field takes the Climote device id, "password"
        # takes the account username and "passcode" takes the account
        # password. This mirrors the live service; do not "fix" it.
        self._creds = {
            "username": climote_id,
            "password": username,
            "passcode": password,
        }
        self._token: str | None = None
        self._schedule_id: str | None = None
        self._poll_interval = poll_interval
        self._poll_timeout = poll_timeout
        self._lock = asyncio.Lock()
        self.zone_names: dict[int, str] = {}

    async def async_close(self) -> None:
        """Close the underlying session."""
        await self._session.close()

    async def _request(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> str:
        """Perform a request, mapping transport errors to typed exceptions."""
        try:
            response = await self._session.request(
                method, url, data=data, headers=headers, timeout=REQUEST_TIMEOUT
            )
        except TimeoutError as err:
            raise ClimoteTimeoutError(f"Timeout requesting {url}") from err
        except aiohttp.ClientError as err:
            # Do not interpolate str(err): it can embed request details.
            raise ClimoteConnectionError(
                f"Connection error requesting {url}: {type(err).__name__}"
            ) from err

        if response.status in (401, 403):
            raise ClimoteAuthError(f"Climote returned HTTP {response.status}")
        if response.status >= 400:
            raise ClimoteResponseError(
                f"Climote returned HTTP {response.status} for {url}"
            )
        try:
            return await response.text()
        except TimeoutError as err:
            raise ClimoteTimeoutError(f"Timeout reading response from {url}") from err
        except aiohttp.ClientError as err:
            raise ClimoteConnectionError(
                f"Connection error reading {url}: {type(err).__name__}"
            ) from err

    async def _login(self) -> None:
        """Log in and capture the CSRF token and heating schedule id."""
        text = await self._request("POST", LOGIN_URL, data=self._creds)
        soup = BeautifulSoup(text, "html.parser")

        # A re-displayed login form (it has a passcode field) means the
        # credentials were rejected. The logged-in dashboard has no such field.
        if soup.find("input", attrs={"name": "passcode"}) is not None:
            raise ClimoteAuthError("Climote rejected the credentials")

        token_input = soup.find("input", attrs={"name": TOKEN_FIELD})
        token = token_input.get("value") if token_input is not None else None
        if not token or len(token) < 2:
            raise ClimoteResponseError(
                "Login response did not contain the expected session token"
            )
        self._token = token

        schedule_match = SCHEDULE_ID_RE.search(text)
        if schedule_match:
            self._schedule_id = schedule_match.group(1)
        _LOGGER.debug(
            "Logged in; heating schedule id %s",
            "found" if schedule_match else "not found",
        )

    async def _logout(self) -> None:
        """Log out; failures here are not fatal."""
        try:
            await self._request("GET", LOGOUT_URL)
        except ClimoteError as err:
            _LOGGER.debug("Logout failed: %s", err)

    @asynccontextmanager
    async def _authenticated(self):
        """Serialise operations and wrap them in a login/logout pair."""
        async with self._lock:
            await self._login()
            try:
                yield
            finally:
                await self._logout()

    async def async_validate(self) -> None:
        """Check the credentials; raises a ClimoteError subclass on failure."""
        async with self._authenticated():
            pass

    async def async_get_zones(self) -> dict[int, str]:
        """Fetch the active heating zones (id -> label)."""
        async with self._authenticated():
            zones: dict[int, str] = {}
            if self._schedule_id is not None:
                try:
                    zones = await self._fetch_schedule_zones()
                except ClimoteError as err:
                    _LOGGER.warning(
                        "Could not read zone names from heating schedule: %s", err
                    )
            if not zones:
                # Fall back to the zones present in the cached status.
                status = await self._get_status(force=False)
                zones = {zone_id: f"Zone {zone_id}" for zone_id in status.zones}
            self.zone_names = zones
            return zones

    async def _fetch_schedule_zones(self) -> dict[int, str]:
        """Parse zone labels from the heating schedule XML."""
        text = await self._request("GET", GET_SCHEDULE_URL + str(self._schedule_id))
        try:
            root = ET.fromstring(text)
        except ET.ParseError as err:
            raise ClimoteResponseError("Heating schedule was not valid XML") from err

        zones: dict[int, str] = {}
        for index, zone in enumerate(root.findall(".//zone"), start=1):
            active = (zone.findtext("active") or "").strip()
            label = (zone.findtext("label") or "").strip() or f"Zone {index}"
            if active == "1":
                zones[index] = label
        if not zones:
            raise ClimoteResponseError("Heating schedule contained no active zones")
        return zones

    async def async_get_status(self, *, force: bool = True) -> ClimoteStatus:
        """Fetch device status.

        With force=True the Climote service contacts the device (over SMS) and
        we poll until the response arrives; force=False returns the service's
        cached status immediately.
        """
        async with self._authenticated():
            return await self._get_status(force=force)

    async def _get_status(self, *, force: bool) -> ClimoteStatus:
        fetched_at = datetime.now(UTC)
        if force:
            await self._request("POST", STATUS_FORCE_URL, data=self._creds)
            headers = {"X-Requested-With": "XMLHttpRequest"}
            loop = asyncio.get_running_loop()
            deadline = loop.time() + self._poll_timeout
            while True:
                text = await self._request(
                    "POST", STATUS_RESPONSE_URL, data=self._creds, headers=headers
                )
                if text.strip() != "0":
                    break
                if loop.time() >= deadline:
                    raise ClimoteTimeoutError(
                        "Timed out waiting for a status response from the "
                        "Climote device (it may be offline)"
                    )
                await asyncio.sleep(self._poll_interval)
            return parse_status_response(text, self.zone_names, fetched_at)
        else:
            # Cached status is the fast startup/polling path. A physical
            # controller refresh is handled separately in the coordinator.
            # Climote expects the account fields even on the cached-status GET.
            # Omitting the request body returns a non-status response from the
            # legacy manager endpoint despite an authenticated session.
            # One bounded retry handles transient empty/malformed cached
            # responses without initiating any physical SMS refresh.
            for attempt in range(2):
                text = await self._request("GET", STATUS_CACHED_URL, data=self._creds)
                try:
                    return parse_status_response(text, self.zone_names, fetched_at)
                except ClimoteResponseError:
                    if attempt:
                        raise
                    await asyncio.sleep(0.25)
        raise AssertionError("Unreachable cached status retry branch")

    async def async_boost(self, zone_id: int, hours: float) -> None:
        """Boost a zone for the given number of hours (0 stops the boost)."""
        async with self._authenticated():
            data = {
                f"zoneIds[{zone_id}]": str(hours),
                TOKEN_FIELD: self._token,
            }
            await self._request("POST", BOOST_URL, data=data)

    async def async_stop_boost(self, zone_id: int) -> None:
        """Stop an active boost on a zone."""
        async with self._authenticated():
            data = {
                f"zoneIds[{zone_id}]": "0",
                TOKEN_FIELD: self._token,
            }
            await self._request("POST", BOOST_URL, data=data)

    async def async_set_target_temperature(
        self, zone_id: int, temperature: float
    ) -> None:
        """Set the target temperature for a zone."""
        async with self._authenticated():
            data = {
                f"temp-set-input[{zone_id}]": str(int(temperature)),
                "do": "Set",
                TOKEN_FIELD: self._token,
            }
            await self._request("POST", SET_TEMP_URL, data=data)
