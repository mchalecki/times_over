import asyncio
import contextlib
from collections import defaultdict
from dataclasses import dataclass

from times_over.db import now_ms
from times_over.services.room_service import RoomService


@dataclass(eq=False)
class Subscriber:
    player_id: str
    queue: asyncio.Queue[tuple[str, str]]


class RealtimeService:
    """In-process SSE fan-out hub with viewer-scoped snapshots and server-side turn timers."""

    def __init__(self, room_service: RoomService) -> None:
        self.room_service = room_service
        self._subscribers: dict[str, set[Subscriber]] = defaultdict(set)
        self._turn_timers: dict[str, asyncio.Task[None]] = {}

    def subscribe(self, room_id: str, player_id: str) -> Subscriber:
        sub = Subscriber(player_id=player_id, queue=asyncio.Queue(maxsize=32))
        self._subscribers[room_id].add(sub)
        return sub

    def unsubscribe(self, room_id: str, subscriber: Subscriber) -> None:
        subs = self._subscribers.get(room_id)
        if not subs:
            return
        subs.discard(subscriber)
        if not subs:
            self._subscribers.pop(room_id, None)

    def count_room_subscribers(self, room_id: str) -> int:
        return len(self._subscribers.get(room_id, ()))

    def count_total_subscribers(self) -> int:
        return sum(len(subs) for subs in self._subscribers.values())

    def notify_kicked(self, room_id: str, player_id: str) -> None:
        subs = list(self._subscribers.get(room_id, ()))
        for sub in subs:
            if sub.player_id == player_id:
                self._enqueue(sub, ("kicked", "{}"))

    async def broadcast_room(self, room_id: str) -> None:
        subs = list(self._subscribers.get(room_id, ()))
        if not subs:
            return
        for sub in subs:
            try:
                snapshot = self.room_service.build_snapshot(room_id, sub.player_id)
                payload = snapshot.model_dump_json(by_alias=True)
            except Exception:
                continue
            self._enqueue(sub, ("state", payload))

    def _enqueue(self, sub: Subscriber, item: tuple[str, str]) -> None:
        if sub.queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                sub.queue.get_nowait()
        with contextlib.suppress(asyncio.QueueFull):
            sub.queue.put_nowait(item)

    def schedule_turn_timeout(self, room_id: str, ends_at_ms: int) -> None:
        self.cancel_turn_timer(room_id)
        delay_seconds = max(0.0, (ends_at_ms - now_ms()) / 1000.0) + 0.05

        async def _wait_and_expire() -> None:
            try:
                await asyncio.sleep(delay_seconds)
                expired = self.room_service._expire_active_turn_if_needed(room_id)
                if expired:
                    await self.broadcast_room(room_id)
            except asyncio.CancelledError:
                return
            finally:
                current = self._turn_timers.get(room_id)
                if current is asyncio.current_task():
                    self._turn_timers.pop(room_id, None)

        self._turn_timers[room_id] = asyncio.create_task(_wait_and_expire())

    def cancel_turn_timer(self, room_id: str) -> None:
        task = self._turn_timers.pop(room_id, None)
        if task is not None and not task.done():
            task.cancel()

    def recover_active_timers(self) -> None:
        """Reschedule timers for any ACTIVE turns after server restart."""
        with self.room_service.db.read() as conn:
            rows = conn.execute(
                """
                SELECT r.id AS room_id, t.ends_at
                FROM rooms r
                JOIN turns t ON t.id = r.active_turn_id
                WHERE t.status = 'ACTIVE'
                """
            ).fetchall()
        for row in rows:
            if row["ends_at"] <= now_ms():
                self.room_service._expire_active_turn_if_needed(row["room_id"])
            else:
                self.schedule_turn_timeout(row["room_id"], row["ends_at"])

    async def shutdown(self) -> None:
        for task in list(self._turn_timers.values()):
            task.cancel()
        self._turn_timers.clear()
