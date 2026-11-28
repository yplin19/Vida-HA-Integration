"""Async client for the vida gateway LAN API.

Self-contained (no Home Assistant imports) and testable: all HTTP goes through
an injectable ``transport`` coroutine, so unit tests script responses without a
real server or aiohttp. The default transport uses aiohttp at runtime.

Auth model (from the gateway): JWT bearer, obtained via POST /api/login; there
is no refresh endpoint, so on a 401 we log in again once and retry.
"""
from __future__ import annotations

import asyncio
import json
import logging
from json import loads as _json_loads
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional

Transport = Callable[[str, str, dict, Optional[Any]], Awaitable[tuple]]

_WS_RECONNECT_MIN = 3
_WS_RECONNECT_MAX = 60


class VidaError(Exception):
    """Base error."""


class VidaAuthError(VidaError):
    """Login failed or still unauthorized after re-login."""


class VidaApiError(VidaError):
    """Non-auth HTTP error from the gateway. ``status`` is the HTTP status, if any."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class VidaDriverNotRunning(VidaApiError):
    """The gateway's Z-Wave driver is stopped (it answers "Driver not running")."""


def _is_driver_not_running(body: Any) -> bool:
    text = body.get("error") if isinstance(body, dict) else body
    return isinstance(text, str) and "driver not running" in text.lower()


@dataclass(frozen=True)
class ValueUpdate:
    """A live value change pushed over the /ws/zwave WebSocket."""

    node_id: int
    cc: int
    endpoint: int
    property: str
    property_key: Optional[str]
    value: Any


def parse_event(msg: dict) -> Optional[ValueUpdate]:
    """Parse a gateway WS message into a ValueUpdate, or None if it isn't one.

    The gateway's native /ws/zwave events are ``{"event": name, "data": {...}}``
    (no "type" wrapper). A value change is ``event == "value_updated"`` with
    ``data`` carrying a node id, command class (``ccId``/``commandClass``),
    ``property`` and a ``value``. Everything else (lifecycle events, request
    responses, ...) returns None.
    """
    if not isinstance(msg, dict) or msg.get("event") != "value_updated":
        return None
    data = msg.get("data")
    if not isinstance(data, dict) or "value" not in data:
        return None
    node_id = data.get("nodeId")
    cc = data.get("ccId", data.get("commandClass"))
    prop = data.get("property")
    if node_id is None or cc is None or prop is None:
        return None
    return ValueUpdate(
        node_id=int(node_id),
        cc=int(cc),
        endpoint=int(data.get("endpoint", 0) or 0),
        property=prop,
        property_key=data.get("propertyKey"),
        value=data["value"],
    )


# Node-lifecycle events after which the gateway's own web app reloads its node
# list. node_ready also fires when a (re-)interview finishes.
# "_connected" is synthesized by VidaWsClient on every (re)connect: events sent
# while the socket was down (e.g. during a driver restart) are lost, so resync.
_REFRESH_EVENTS = {"node_added", "node_removed", "node_ready", "driver_status", "_connected"}
_REFRESH_ON_SUCCESS_EVENTS = {"node_replaced", "remove_failed_node_result"}


def needs_refresh(msg: dict) -> bool:
    """True if this WS message means the node list/model should be re-fetched."""
    if not isinstance(msg, dict):
        return False
    event = msg.get("event")
    if event in _REFRESH_EVENTS:
        return True
    if event in _REFRESH_ON_SUCCESS_EVENTS:
        data = msg.get("data")
        return isinstance(data, dict) and bool(data.get("success"))
    return False


class VidaClient:
    """REST client for the vida gateway."""

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        *,
        session: Any = None,
        transport: Optional[Transport] = None,
        token: Optional[str] = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._user = username
        self._pass = password
        self._session = session
        self._transport = transport or self._aiohttp_transport
        self._token = token

    @property
    def token(self) -> Optional[str]:
        return self._token

    async def _aiohttp_transport(self, method, url, headers, json):
        async with self._session.request(method, url, headers=headers, json=json) as resp:
            text = await resp.text()
            try:
                body = _json_loads(text) if text else None
            except ValueError:
                body = text  # plain-text error such as "Driver not running"
            return resp.status, body

    async def login(self) -> str:
        status, body = await self._transport(
            "POST",
            f"{self._base}/api/login",
            {"Content-Type": "application/json"},
            {"username": self._user, "password": self._pass},
        )
        if status in (401, 403):
            raise VidaAuthError(f"login rejected (status {status})")
        if status != 200 or not isinstance(body, dict) or not body.get("token"):
            # e.g. 5xx while the gateway restarts: transient, not bad credentials
            detail = f": {str(body)[:200]}" if body else ""
            raise VidaApiError(f"login failed (status {status}){detail}", status)
        self._token = body["token"]
        return self._token

    async def _request(self, method: str, path: str, json: Optional[Any] = None) -> Any:
        if not self._token:
            await self.login()
        for attempt in (1, 2):
            headers = {"Authorization": f"Bearer {self._token}"}
            if json is not None:
                headers["Content-Type"] = "application/json"
            status, body = await self._transport(method, f"{self._base}{path}", headers, json)
            if status == 401:
                if attempt == 1:
                    await self.login()
                    continue
                raise VidaAuthError(f"unauthorized after re-login: {method} {path}")
            if _is_driver_not_running(body) and (status >= 400 or isinstance(body, dict) and body.get("success") is False):
                raise VidaDriverNotRunning(
                    f"{method} {path} -> {status}: Driver not running", status
                )
            if status >= 400:
                detail = f": {str(body)[:200]}" if body else ""
                raise VidaApiError(f"{method} {path} -> {status}{detail}", status)
            if isinstance(body, dict) and body.get("success") is False:
                # Action endpoints reply 200 {"success": false, "error": "..."} on failure.
                raise VidaApiError(f"{method} {path} failed: {body.get('error') or body}", status)
            return body
        raise VidaApiError("unreachable")  # pragma: no cover

    # --- Z-Wave endpoints -------------------------------------------------
    async def get_nodes(self) -> Any:
        return await self._request("GET", "/api/zwave/nodes")

    async def get_node(self, node_id: int) -> Any:
        return await self._request("GET", f"/api/zwave/nodes/{node_id}")

    async def send_command(
        self, node_id: int, cc: int, command: str, args: Any, endpoint: int = 0
    ) -> Any:
        return await self._request(
            "POST",
            f"/api/zwave/nodes/{node_id}/command",
            {"cc": cc, "command": command, "args": args, "endpoint": endpoint},
        )

    async def zwave_driver_running(self) -> bool:
        """True if the Z-Wave driver answers, False if it reports "Driver not running"."""
        try:
            await self._request("GET", "/api/zwave/controller")
        except VidaDriverNotRunning:
            return False
        return True

    async def start_driver(self) -> Any:
        return await self._driver_action("start")

    async def restart_driver(self) -> Any:
        return await self._driver_action("restart")

    async def start_inclusion(self) -> Any:
        return await self._request("POST", "/api/zwave/inclusion/start", {})

    async def stop_inclusion(self) -> Any:
        return await self._request("POST", "/api/zwave/inclusion/stop", {})

    async def start_exclusion(self) -> Any:
        return await self._request("POST", "/api/zwave/exclusion/start", {})

    async def stop_exclusion(self) -> Any:
        return await self._request("POST", "/api/zwave/exclusion/stop", {})

    async def _driver_action(self, action: str) -> Any:
        """POST /api/zwave/driver/<action>.

        The gateway restarts its Z-Wave service while this request is in flight, so
        the web server usually answers 502 "Gateway unreachable" even though the
        driver does stop and start. Treat that as "in progress", not a failure.
        """
        try:
            return await self._request("POST", f"/api/zwave/driver/{action}", {})
        except VidaApiError as err:
            if err.status == 502:
                return None
            raise

    async def interview_node(self, node_id: int) -> Any:
        """Ask the gateway to re-interview a node (sleeping nodes: on next wake-up)."""
        return await self._request("POST", f"/api/zwave/nodes/{node_id}/interview", {})

    async def system(self) -> Any:
        return await self._request("GET", "/api/system")

    async def version(self) -> Any:
        return await self._request("GET", "/api/version")



@dataclass(frozen=True)
class Snapshot:
    """Result of one refresh. ``nodes`` is None when the driver is stopped."""

    driver_running: Optional[bool]
    nodes: Optional[Dict[int, dict]]


def _as_node_list(payload: Any) -> List[dict]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("nodes", "data"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def _as_node(payload: Any) -> dict:
    if isinstance(payload, dict) and "values" not in payload and isinstance(payload.get("data"), dict):
        return payload["data"]
    return payload if isinstance(payload, dict) else {}


async def fetch_snapshot(client: "VidaClient") -> Snapshot:
    """Fetch driver state and, if it is running, every node's full model.

    A stopped driver is a normal state (not an error): it returns
    ``Snapshot(False, None)`` so the caller can keep its last-known nodes.
    Auth errors and other API/network errors propagate.
    """
    try:
        running: Optional[bool] = await client.zwave_driver_running()
    except VidaAuthError:
        raise
    except VidaApiError:
        running = None  # controller endpoint unhappy; let the node fetch decide
    if running is False:
        return Snapshot(False, None)
    try:
        nodes: Dict[int, dict] = {}
        for entry in _as_node_list(await client.get_nodes()):
            node_id = entry.get("id")
            if node_id is not None:
                nodes[node_id] = _as_node(await client.get_node(node_id))
    except VidaDriverNotRunning:
        return Snapshot(False, None)
    return Snapshot(True, nodes)

class VidaWsClient:
    """Maintains a /ws/zwave connection and forwards parsed events.

    I/O glue (not unit-tested standalone); the message parsing it relies on
    (:func:`parse_event`) is covered by tests. Reconnects with capped backoff.
    """

    def __init__(self, session: Any, base_url: str, client: "VidaClient", on_event, logger=None) -> None:
        self._session = session
        self._base = base_url.rstrip("/")
        self._client = client
        self._on_event = on_event
        self._log = logger or logging.getLogger(__name__)
        self._stop = False

    def _ws_url(self, token: str) -> str:
        scheme = "wss" if self._base.startswith("https") else "ws"
        host = self._base.split("://", 1)[-1]
        return f"{scheme}://{host}/ws/zwave?token={token}"

    async def run(self) -> None:
        import aiohttp

        backoff = _WS_RECONNECT_MIN
        while not self._stop:
            try:
                token = self._client.token or await self._client.login()
                async with self._session.ws_connect(self._ws_url(token), heartbeat=30) as ws:
                    backoff = _WS_RECONNECT_MIN
                    self._on_event({"event": "_connected"})
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            try:
                                data = json.loads(msg.data)
                            except ValueError:
                                continue
                            try:
                                self._on_event(data)
                            except Exception:  # noqa: BLE001
                                self._log.exception("vida ws handler error")
                        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
            except aiohttp.WSServerHandshakeError as err:
                if getattr(err, "status", None) == 401:
                    self._client._token = None  # force re-login next loop
                self._log.debug("vida ws handshake failed: %s", err)
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                self._log.debug("vida ws error: %s", err)
            if self._stop:
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, _WS_RECONNECT_MAX)

    def stop(self) -> None:
        self._stop = True
