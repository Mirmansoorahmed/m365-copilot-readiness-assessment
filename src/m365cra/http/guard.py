"""Read-only HTTP guard.

Every outbound request from an adapter passes through ``ReadOnlyGuard.check``.
Allowed: GET and HEAD, plus two read-type POSTs:

* ``$batch`` when every sub-request is a GET (Graph allows at most 20);
* ``extractSensitivityLabels`` only when the ``graph-extract`` label mode
  was explicitly switched on.

Anything else raises ``WriteBlocked`` before the request leaves the process.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

MAX_BATCH = 20
READ_VERBS = frozenset({"GET", "HEAD"})


class WriteBlocked(PermissionError):
    """Raised when a request is not on the read-only allowlist."""


@dataclass(frozen=True)
class ReadOnlyGuard:
    graph_extract: bool = False

    def check(self, method: str, url: str, body: dict | None = None) -> None:
        verb = (method or "").upper()
        path = urlparse(url).path.rstrip("/")
        if verb in READ_VERBS:
            return
        if verb == "POST":
            if path.endswith("/$batch"):
                self._check_batch(body)
                return
            if path.endswith("/extractSensitivityLabels"):
                if not self.graph_extract:
                    raise WriteBlocked(
                        "extractSensitivityLabels needs --label-source graph-extract (off by default)"
                    )
                return
        raise WriteBlocked(f"{verb} {path} is not allowed: this tool is read-only")

    @staticmethod
    def _check_batch(body: dict | None) -> None:
        requests = (body or {}).get("requests")
        if not isinstance(requests, list) or not requests:
            raise WriteBlocked("$batch body must contain a non-empty 'requests' list")
        if len(requests) > MAX_BATCH:
            raise WriteBlocked(f"$batch holds {len(requests)} requests; the limit is {MAX_BATCH}")
        for sub in requests:
            if str(sub.get("method", "")).upper() != "GET":
                raise WriteBlocked(f"$batch sub-request {sub.get('id')} is not a GET")
