"""Append-only, hash-chained JSONL tool audit log.

Each entry stores the SHA-256 of the previous entry, so editing, deleting or
reordering any line breaks the chain and ``verify_chain`` reports where.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

GENESIS = "0" * 64


def _digest(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


class AuditLog:
    def __init__(self, path: str | Path, clock=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._prev = GENESIS
        self._seq = 0
        if self.path.exists():
            ok, n, last = verify_chain(self.path)
            if not ok:
                raise ValueError(f"audit log {self.path} is broken at line {n}; refusing to append")
            self._prev, self._seq = last, n

    def append(self, kind: str, **data) -> dict:
        entry = {"seq": self._seq + 1, "kind": kind, "data": data, "prev": self._prev}
        if self._clock is not None:
            entry["ts"] = self._clock()
        entry["hash"] = _digest(entry)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
        self._prev, self._seq = entry["hash"], entry["seq"]
        return entry


def verify_chain(path: str | Path) -> tuple[bool, int, str]:
    """Return (ok, entries_checked_or_bad_line, last_hash)."""
    prev = GENESIS
    n = 0
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        entry = json.loads(line)
        if entry.get("prev") != prev or entry.get("seq") != n or _digest(entry) != entry.get("hash"):
            return False, n, prev
        prev = entry["hash"]
    return True, n, prev
