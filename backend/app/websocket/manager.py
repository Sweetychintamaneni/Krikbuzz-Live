import asyncio
from collections import defaultdict
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect


class LiveHub:
    def __init__(self) -> None:
        self._clients: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def replay_then_subscribe(
        self, match_id: str, socket: WebSocket, replay_events: list[dict[str, Any]]
    ) -> None:
        try:
            for event in replay_events:
                await asyncio.wait_for(socket.send_json(event), timeout=1.0)
        except (asyncio.TimeoutError, OSError, WebSocketDisconnect):
            await socket.close(code=1013)
            return
        async with self._lock:
            self._clients[match_id].add(socket)

    async def unsubscribe(self, match_id: str, socket: WebSocket) -> None:
        async with self._lock:
            self._clients[match_id].discard(socket)
            if not self._clients[match_id]:
                self._clients.pop(match_id, None)

    async def publish(self, match_id: str, event: dict[str, Any]) -> None:
        async with self._lock:
            clients = tuple(self._clients.get(match_id, ()))

        results = await asyncio.gather(
            *(
                asyncio.wait_for(socket.send_json(event), timeout=1.0)
                for socket in clients
            ),
            return_exceptions=True,
        )
        stale = [
            socket
            for socket, result in zip(clients, results)
            if isinstance(result, BaseException)
        ]
        if stale:
            async with self._lock:
                for socket in stale:
                    self._clients[match_id].discard(socket)
                if not self._clients[match_id]:
                    self._clients.pop(match_id, None)