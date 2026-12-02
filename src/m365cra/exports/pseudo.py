"""Pseudonymise people in anything that leaves the tool (reports, SIEM events)."""
from __future__ import annotations

import hashlib
import hmac
import re


class Pseudonymiser:
    def __init__(self, key: bytes, principals=(), enabled: bool = True):
        self.key = key
        self.enabled = enabled
        ids = sorted((p.id for p in principals if p.kind in ("user", "guest")), key=len, reverse=True)
        self._re = re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, ids)) + r")(?![\w-])") if ids else None
        self._kind = {p.id: p.kind for p in principals}

    def pid(self, principal_id: str) -> str:
        if not self.enabled:
            return principal_id
        prefix = "guest" if self._kind.get(principal_id) == "guest" else "user"
        return f"{prefix}-" + hmac.new(self.key, principal_id.encode(), hashlib.sha256).hexdigest()[:8]

    def text(self, s: str) -> str:
        if not self.enabled or self._re is None:
            return s
        return self._re.sub(lambda m: self.pid(m.group(1)), s)
