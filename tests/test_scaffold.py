import json
import subprocess
import sys

import pytest

from m365cra.audit import AuditLog, verify_chain
from m365cra.http import ReadOnlyGuard, WriteBlocked


def test_core_imports_without_cloud_dependencies():
    code = (
        "import sys, m365cra, m365cra.cli;"
        "bad=[m for m in ('msal','requests','azure','msgraph') if m in sys.modules];"
        "print(bad); sys.exit(1 if bad else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


@pytest.mark.parametrize("verb", ["GET", "HEAD", "get"])
def test_guard_allows_reads(verb):
    ReadOnlyGuard().check(verb, "https://graph.microsoft.com/v1.0/sites/x")


@pytest.mark.parametrize("verb", ["PUT", "PATCH", "DELETE", "POST", "MERGE", "OPTIONS", ""])
def test_guard_blocks_every_other_verb(verb):
    with pytest.raises(WriteBlocked):
        ReadOnlyGuard().check(verb, "https://graph.microsoft.com/v1.0/sites/x/permissions")


def test_guard_batch_only_with_gets():
    g = ReadOnlyGuard()
    g.check("POST", "https://graph.microsoft.com/v1.0/$batch",
            {"requests": [{"id": "1", "method": "GET", "url": "/sites/a"}]})
    with pytest.raises(WriteBlocked):
        g.check("POST", "https://graph.microsoft.com/v1.0/$batch",
                {"requests": [{"id": "1", "method": "GET", "url": "/a"},
                              {"id": "2", "method": "DELETE", "url": "/a/permissions/1"}]})
    with pytest.raises(WriteBlocked):
        g.check("POST", "https://graph.microsoft.com/v1.0/$batch",
                {"requests": [{"id": str(i), "method": "GET", "url": "/a"} for i in range(21)]})


def test_guard_extract_labels_only_when_enabled():
    url = "https://graph.microsoft.com/v1.0/drives/d/items/i/extractSensitivityLabels"
    with pytest.raises(WriteBlocked):
        ReadOnlyGuard().check("POST", url)
    ReadOnlyGuard(graph_extract=True).check("POST", url)


def test_audit_chain_verifies_and_detects_tampering(tmp_path):
    p = tmp_path / "audit.jsonl"
    log = AuditLog(p)
    for i in range(5):
        log.append("api_call", method="GET", url=f"/sites/{i}")
    assert verify_chain(p) == (True, 5, log._prev)

    lines = p.read_text().splitlines()
    e = json.loads(lines[2]); e["data"]["url"] = "/sites/evil"; lines[2] = json.dumps(e)
    p.write_text("\n".join(lines) + "\n")
    ok, bad_line, _ = verify_chain(p)
    assert not ok and bad_line == 3
    with pytest.raises(ValueError):
        AuditLog(p)


def test_audit_chain_detects_deleted_line(tmp_path):
    p = tmp_path / "audit.jsonl"
    log = AuditLog(p)
    for i in range(3):
        log.append("run", step=i)
    lines = p.read_text().splitlines()
    p.write_text("\n".join([lines[0], lines[2]]) + "\n")
    assert verify_chain(p)[0] is False
