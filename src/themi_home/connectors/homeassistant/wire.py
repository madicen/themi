"""IN17a: the real WebSocket to a Home Assistant. Tests use `tests/fakes/home_assistant.py`."""

from __future__ import annotations

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from themi_home.connectors.homeassistant.link import Closed, HomeAssistantError, Wire

LARGEST = 32 * 1024 * 1024  # a big house's list of everything


class _Straight(connect):
    """Never sent elsewhere: the token is for the address an admin typed."""

    def process_redirect(self, exc: Exception) -> Exception | str:
        return exc


class SocketWire:
    def __init__(self, socket: ClientConnection) -> None:
        self._socket = socket

    async def send(self, message: str) -> None:
        try:
            await self._socket.send(message)
        except ConnectionClosed as exc:
            raise Closed from exc

    async def recv(self) -> str:
        try:
            received = await self._socket.recv()
        except ConnectionClosed as exc:
            raise Closed from exc
        return received if isinstance(received, str) else received.decode()

    async def close(self) -> None:
        await self._socket.close()


async def open_wire(address: str) -> Wire:
    """`address` is http or https; its WebSocket is beside it."""
    url = address.replace("http", "ws", 1) + "/api/websocket"
    try:
        # `proxy=None`: it's in the house, so no proxy sees the token
        return SocketWire(await _Straight(url, open_timeout=15, max_size=LARGEST, proxy=None))
    except (OSError, WebSocketException, TimeoutError) as exc:
        raise HomeAssistantError("Home Assistant couldn't be reached at that address.") from exc
