"""Write files to a hand-off folder, or queue them locally if it is unavailable."""
from __future__ import annotations

import os
from pathlib import Path


class Unavailable(OSError):
    pass


def deliver(files: dict, target: Path | None, queue: Path, available: bool = True) -> dict:
    """files: name -> text. Returns {"delivered": bool, "path": str, "error": str|None}."""
    if available and target is not None:
        try:
            target.mkdir(parents=True, exist_ok=True)
            if not os.access(target, os.W_OK):
                raise Unavailable(f"{target} is not writable")
            for name, text in files.items():
                (target / name).write_text(text, encoding="utf-8")
            return {"delivered": True, "path": str(target), "error": None}
        except OSError as exc:
            error = str(exc)
    else:
        error = "target marked unavailable"
    queue.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (queue / name).write_text(text, encoding="utf-8")
    return {"delivered": False, "path": str(queue), "error": error}
