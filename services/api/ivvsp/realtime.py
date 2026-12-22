"""WebSocket hub for live detections, alerts and device health (FR-02, FR-04).

Clients connect to ``/ws?token=<access token>``. Staff receive the events that their role may see,
for their own zones (and guards only for their gates); citizens receive only their own notifications.

Event envelope::

    {"event": "detection.created", "zone_id": "...", "data": {...}, "ts": "ISO-8601"}
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

log = logging.getLogger("ivvsp.realtime")
CHANNEL = "ivvsp_events"
NOTIFY_LIMIT = 7900          # PostgreSQL NOTIFY payloads must stay under 8000 bytes


# The permission a client needs for each kind of event; other kinds go to all staff in reach
EVENT_PERMISSION = {"detection": "live.view", "camera": "live.view", "edge": "live.view", "alert": "alerts.view",
                    "gate": "gatelog.view"}


@dataclass(eq=False)
class Client:
    ws: WebSocket
    user_id: uuid.UUID
    role: str
    permissions: frozenset[str] = frozenset()
    zone_ids: frozenset[str] | None = frozenset()      # None: every zone
    gate_ids: frozenset[str] | None = None             # guards: only these gates
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=500))


class Hub:
    """Fan-out of events to WebSocket clients.

    With the PostgreSQL bus enabled, ``publish`` sends ``NOTIFY ivvsp_events`` and a
    listener thread in *every* API process delivers the event to that process's own
    clients. This keeps the API stateless, so it can run as several processes or servers
    behind a load balancer (NFR-16) without Redis. Without the bus (tests, or the bus
    unavailable) events are delivered in-process only.
    """

    def __init__(self) -> None:
        self.clients: set[Client] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._engine = None
        self._dsn: str | None = None
        self._stop = threading.Event()
        self._listener: threading.Thread | None = None
        self.bus_connected = False

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def add(self, client: Client) -> None:
        self.clients.add(client)

    def remove(self, client: Client) -> None:
        self.clients.discard(client)

    @staticmethod
    def _wants(client: Client, message: str, zone_id: str | None, user_ids: set[str] | None) -> bool:
        if user_ids is not None:
            return str(client.user_id) in user_ids
        if client.role == "citizen":
            return False
        env = json.loads(message)
        needed = EVENT_PERMISSION.get(env["event"].split(".")[0])
        if needed is not None and needed not in client.permissions:
            return False
        if client.gate_ids is not None and env["event"].startswith("gate.") \
                and env["data"].get("gate_id") not in client.gate_ids:
            return False
        return client.zone_ids is None or (zone_id is not None and zone_id in client.zone_ids)

    def _fanout(self, message: str, zone_id: str | None, user_ids: set[str] | None) -> None:
        for client in list(self.clients):
            if self._wants(client, message, zone_id, user_ids):
                try:
                    client.queue.put_nowait(message)
                except asyncio.QueueFull:
                    pass  # slow client: drop rather than block the publisher

    # ------------------------------------------------------------------ PostgreSQL bus
    def start_bus(self, engine, dsn: str) -> None:
        """Start the LISTEN thread; publish() then goes through NOTIFY."""
        self._engine, self._dsn = engine, dsn
        self._stop.clear()
        self._listener = threading.Thread(target=self._listen, name="ivvsp-realtime-listen", daemon=True)
        self._listener.start()

    def stop_bus(self) -> None:
        self._stop.set()
        self._engine = None

    def _listen(self) -> None:
        import psycopg

        while not self._stop.is_set():
            try:
                with psycopg.connect(self._dsn, autocommit=True) as conn:
                    conn.execute(f"LISTEN {CHANNEL}")
                    self.bus_connected = True
                    log.info("realtime bus listening on '%s'", CHANNEL)
                    while not self._stop.is_set():
                        for n in conn.notifies(timeout=1.0):
                            self._deliver(n.payload)
            except Exception as exc:  # database restart etc.: reconnect
                self.bus_connected = False
                if not self._stop.is_set():
                    log.warning("realtime bus disconnected (%s); reconnecting", exc)
                    self._stop.wait(2)
        self.bus_connected = False

    def _deliver(self, payload: str) -> None:
        try:
            env = json.loads(payload)
        except ValueError:
            return
        ids = set(env["u"]) if env.get("u") is not None else None
        self._schedule(env["m"], env.get("z"), ids)

    def _schedule(self, message: str, z: str | None, user_ids: set[str] | None) -> None:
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

    def _notify(self, message: str, z: str | None, user_ids: set[str] | None) -> bool:
        payload = json.dumps({"m": message, "z": z, "u": sorted(user_ids) if user_ids is not None else None})
        if len(payload.encode()) > NOTIFY_LIMIT:
            return False
        from sqlalchemy import text

        try:
            with self._engine.begin() as conn:
                conn.execute(text("SELECT pg_notify(:c, :p)"), {"c": CHANNEL, "p": payload})
            return True
        except Exception as exc:
            log.warning("NOTIFY failed (%s); delivering locally", exc)
            return False

    # ------------------------------------------------------------------ publish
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
        if self._engine is not None and self.bus_connected and self._notify(message, z, user_ids):
            return                       # every process (this one included) delivers it from the bus
        self._schedule(message, z, user_ids)


hub = Hub()
