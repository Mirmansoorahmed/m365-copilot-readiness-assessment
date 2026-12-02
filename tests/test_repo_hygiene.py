"""Secret scan over tracked files (runs in CI with the rest of the suite)."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    "private key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "client secret value": re.compile(r"client_secret\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
    "AWS access key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "Azure storage key": re.compile(r"AccountKey=[A-Za-z0-9+/=]{40,}"),
    "GitHub token": re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"),
    "bearer token": re.compile(r"Bearer\s+eyJ[A-Za-z0-9_\-]{20,}"),
}


def tracked_files():
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        return [ROOT / f for f in out.splitlines()]
    except (OSError, subprocess.CalledProcessError):
        return [p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]


def test_no_secrets_in_tracked_files():
    hits = []
    for f in tracked_files():
        if f.suffix in {".png", ".pdf", ".jpg"} or not f.exists():
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for name, rx in PATTERNS.items():
            if rx.search(text):
                hits.append(f"{f.relative_to(ROOT)}: {name}")
    assert not hits, hits
