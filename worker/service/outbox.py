"""Messages waiting to go to the backend, in the order they were made.

- Stored messages (persons, segments) get a `msg_id` and stay until the backend acks them. After a
  reconnect, everything not acked is sent again, in order; the backend ignores repeats.
- Control messages (started, video_ended, error) stay until they have been written once.
- Live messages (heartbeat, live_state, preview frames) never come here: they are dropped while offline.
"""

from __future__ import annotations

import logging
import uuid
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger("outbox")


@dataclass
class _Item:
    msg: dict
    stored: bool
    on_sent: Callable[[], None] | None = None


class Outbox:
    def __init__(self, limit: int = 100_000) -> None:
        self.items: OrderedDict[str, _Item] = OrderedDict()
        self._unsent: deque[str] = deque()
        self.limit = limit
        self.dropped = 0

    def __len__(self) -> int:
        return len(self.items)

    def add(self, msg: dict, stored: bool, on_sent: Callable[[], None] | None = None) -> str:
        key = uuid.uuid4().hex
        if stored:
            msg["msg_id"] = key
        self.items[key] = _Item(msg, stored, on_sent)
        self._unsent.append(key)
        while len(self.items) > self.limit:  # offline for a very long time: lose the oldest, but say so
            old, _ = self.items.popitem(last=False)
            self.dropped += 1
            log.warning("outbox full: dropped message %s (%d so far)", old, self.dropped)
        return key

    def next_unsent(self) -> tuple[str, dict] | None:
        while self._unsent:
            key = self._unsent.popleft()
            if key in self.items:
                return key, self.items[key].msg
        return None

    def mark_sent(self, key: str) -> None:
        item = self.items.get(key)
        if item is not None and not item.stored:
            del self.items[key]
            if item.on_sent:
                item.on_sent()

    def ack(self, msg_ids) -> None:
        for key in msg_ids:
            self.items.pop(key, None)

    def nack(self, msg_id: str | None, retry: bool) -> None:
        """Refused for good: drop it. `retry`: the backend's database was busy; send it again later."""
        if msg_id is None:
            return
        if retry:
            if msg_id in self.items:
                self._unsent.append(msg_id)
        else:
            self.items.pop(msg_id, None)

    def reset(self) -> None:
        """A new connection: everything not acked goes again, in the original order."""
        self._unsent = deque(self.items.keys())
