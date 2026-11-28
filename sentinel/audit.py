"""Append-only JSONL audit log. Every tick decision, order, rejection,
fill and exit is one JSON line, so any run can be replayed and verified.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AuditLog:
    def __init__(self, path: str):
        self.path = path
        self._f = open(path, "a", encoding="utf-8")

    def record(self, event: str, **fields) -> dict:
        entry = {"ts": _now(), "event": event, **fields}
        self._f.write(json.dumps(entry) + "\n")
        self._f.flush()
        return entry

    def close(self) -> None:
        self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
