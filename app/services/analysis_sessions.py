import json
from collections import OrderedDict
from threading import Lock
from time import monotonic
from uuid import uuid4


class AnalysisSessions:
    """Bounded, process-local draft conversations; history is stored separately."""

    def __init__(self, *, ttl: int = 3600, limit: int = 128):
        self._ttl = ttl
        self._limit = limit
        self._entries: OrderedDict[tuple[int, int | None, str], tuple[float, list[dict]]] = OrderedDict()
        self._lock = Lock()

    def _prune(self, now: float) -> None:
        while self._entries:
            timestamp, _ = next(iter(self._entries.values()))
            if now - timestamp < self._ttl and len(self._entries) <= self._limit:
                break
            self._entries.popitem(last=False)

    def _read(self, user_id: int, area_id: int | None, session_id: str | None) -> list[dict]:
        if not session_id:
            return []
        with self._lock:
            self._prune(monotonic())
            entry = self._entries.get((user_id, area_id, session_id))
            return [message.copy() for message in entry[1]] if entry else []

    def begin(self, user_id: int, area_id: int | None, session_id: str | None, prompt: str) -> tuple[str, list[dict]]:
        messages = self._read(user_id, area_id, session_id)
        if session_id and messages:
            return session_id, messages
        return uuid4().hex, [{"role": "system", "content": prompt}]

    def save(self, user_id: int, area_id: int | None, session_id: str, messages: list[dict]) -> None:
        with self._lock:
            now = monotonic()
            key = (user_id, area_id, session_id)
            self._entries[key] = (now, [message.copy() for message in [messages[0], *messages[1:][-16:]]])
            self._entries.move_to_end(key)
            self._prune(now)

    def last_checklist(self, user_id: int, area_id: int | None, session_id: str) -> dict | None:
        for message in reversed(self._read(user_id, area_id, session_id)):
            if message["role"] == "assistant":
                payload = json.loads(message["content"])
                if payload.get("type") == "checklist":
                    return payload
        return None
