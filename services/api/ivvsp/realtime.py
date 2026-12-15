"""WebSocket hub for live detections, alerts and device health (FR-02, FR-04).

Clients connect to ``/ws?token=<access token>``. Admin users receive events for their
zone (super-admins receive everything); citizens receive only their own notifications.

Event envelope::

    {"event": "detection.created", "zone_id": "...", "data": {...}, "ts": "ISO-8601"}
"""
from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket


@dataclass(eq=False)
class Client:
    ws: WebSocket
    user_id: uuid.UUID
    role: str
    zone_id: uuid.UUID | None
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=500))


class Hub:
    def __init__(self) -> None:
        self.clients: set[Client] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def add(self, client: Client) -> None:
        self.clients.add(client)

    def remove(self, client: Client) -> None:
        self.clients.discard(client)

    @staticmethod
    def _wants(client: Client, zone_id: str | None, user_ids: set[str] | None) -> bool:
        if user_ids is not None:
            return str(client.user_id) in user_ids
        if client.role == "citizen":
            return False
        if client.role == "super_admin":
            return True
        return zone_id is not None and client.zone_id is not None and str(client.zone_id) == zone_id

    def _fanout(self, message: str, zone_id: str | None, user_ids: set[str] | None) -> None:
        for client in list(self.clients):
            if self._wants(client, zone_id, user_ids):
                try:
                    client.queue.put_nowait(message)
                except asyncio.QueueFull:
                    pass  # slow client: drop rather than block the publisher

    def publish(self, event: str, data: dict[str, Any], *, zone_id: Any = None,
                user_ids: set[str] | None = None) -> None:
        """Thread-safe: may be called from sync request handlers running in a threadpool."""
        message = json.dumps({
            "event": event,
            "zone_id": str(zone_id) if zone_id else None,
            "data": data,
            "ts": datetime.now(timezone.utc).isoformat(),
        }, default=str)
        z = str(zone_id) if zone_id else None
        if self.loop is None or self.loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self._fanout(message, z, user_ids)
        else:
            self.loop.call_soon_threadsafe(self._fanout, message, z, user_ids)


hub = Hub()
