import csv
import json
import os
import stat

import pytest

from helpers import assess
from m365cra.collector.fixtures import FixtureAdapter
from m365cra.exports.pseudo import Pseudonymiser
from m365cra.exports.report import build_report, render_markdown
from m365cra.exports.servicenow import CSV_FIELDS, export_servicenow
from m365cra.exports.siem import build_events, export_siem
from m365cra.gate import decide
from m365cra.plan.approval import Roster, apply_decisions
from m365cra.plan.planner import build_plan

META = {"run_id": "run-test", "generated_at": "2026-12-02T12:00:00Z", "git_sha": "abc123def456",
        "ruleset": "northwind@1.0.0", "source": "fixtures", "label_source": "import", "tool_version": "0.1.0"}


@pytest.fixture()
def ctx():
    a = assess()
    plan = build_plan(a)
    apply_decisions(plan, Roster("CISO (role)"), [{"action_id": "A-01", "approver": "CISO (role)",
                                                   "decision": "approve"}])
    pseudo = Pseudonymiser(b"k", a.snapshot.principals)
    return a, decide(a), plan, pseudo


def test_servicenow_csv_and_json_shape(ctx, tmp_path):
    a, gate, plan, _ = ctx
    res = export_servicenow(plan, META, tmp_path / "outbox", tmp_path / "queue")
    assert res["delivered"] and res["records"] == len(plan) and res["tasks"] == 2 * len(plan)
    rows = list(csv.DictReader((tmp_path / "outbox" / "change_requests.csv").open()))
    assert list(rows[0].keys()) == CSV_FIELDS and len(rows) == len(plan)
    data = json.loads((tmp_path / "outbox" / "change_requests.json").read_text())
    assert {"run_id", "change_requests", "change_tasks"} <= set(data)
    assert all(r["u_run_id"] == "run-test" and r["backout_plan"] for r in data["change_requests"])
    approved = [r for r in rows if r["approval"] == "approved"]
    assert len(approved) == 1 and approved[0]["u_approved_by"] == "CISO (role)"
    assert plan[0].state == "exported" and res["advanced"] == ["A-01"]


def test_servicenow_down_queues_locally_and_plan_does_not_advance(ctx, tmp_path):
    a, gate, plan, _ = ctx
    res = export_servicenow(plan, META, tmp_path / "outbox", tmp_path / "queue", available=False)
    assert not res["delivered"] and (tmp_path / "queue" / "change_requests.csv").exists()
    assert not (tmp_path / "outbox").exists()
    assert plan[0].state == "approved" and all(p.state == "proposed" for p in plan[1:])


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_servicenow_unwritable_outbox_queues(ctx, tmp_path):
    a, gate, plan, _ = ctx
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    outbox.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        res = export_servicenow(plan, META, outbox, tmp_path / "queue")
    finally:
        outbox.chmod(stat.S_IRWXU)
    assert not res["delivered"] and plan[0].state == "approved"


def test_siem_event_shape(ctx):
    a, gate, plan, pseudo = ctx
    events = build_events(a, gate, META, pseudo)
    kinds = [e["EventType"] for e in events]
    assert kinds.count("ScanCompleted") == 1
    assert kinds.count("ExposureFinding") == len(a.findings)
    assert kinds.count("ReadinessDecision") == len(a.snapshot.sites)
    for e in events:
        assert {"TimeGenerated", "EventVendor", "EventProduct", "EventType", "EventSeverity", "RunId",
                "RuleSetVersion"} <= set(e)
        assert e["EventSeverity"] in {"Informational", "Low", "Medium", "High"}
    blob = json.dumps(events)
    assert "g04" not in blob.replace("lnk-04", "")       # the stale guest is pseudonymised


def test_siem_down_buffers_then_flushes(ctx, tmp_path):
    a, gate, plan, pseudo = ctx
    events = build_events(a, gate, META, pseudo)
    buf = tmp_path / "state" / "siem-buffer.jsonl"
    r1 = export_siem(events, tmp_path / "ingest", buf, available=False)
    assert not r1["delivered"] and len(buf.read_text().splitlines()) == len(events)
    r2 = export_siem(events, tmp_path / "ingest", buf, available=True)
    assert r2["delivered"] and r2["flushed_from_buffer"] == len(events) and not buf.exists()
    assert len(json.loads((tmp_path / "ingest" / "events-run-test.json").read_text())) == 2 * len(events)


def test_report_stamp_and_go_no_go(ctx):
    a, gate, plan, pseudo = ctx
    rep = build_report(a, gate, plan, META, pseudo)
    assert rep["stamp"]["run_id"] == "run-test" and rep["stamp"]["git_sha"] == "abc123def456"
    assert rep["stamp"]["ruleset"] == "northwind@1.0.0"
    assert rep["sites"]["site-works-council"]["decision"] == "not assessed"
    md = render_markdown(rep)
    assert "run-test" in md and "northwind@1.0.0" in md and "abc123def456" in md
    assert "prioritisation device" in md
    assert "NOT ASSESSED" in md


def test_report_pseudonymises_people_by_default(ctx):
    a, gate, plan, pseudo = ctx
    md = render_markdown(build_report(a, gate, plan, META, pseudo))
    people = [p for p in a.snapshot.principals if p.kind in ("user", "guest")]
    for p in people:
        assert p.display_name not in md
    import re
    assert not re.search(r"(?<![\w-])(u\d{3}|g0\d)(?![\w-])", md)
    clear = render_markdown(build_report(a, gate, plan, META, Pseudonymiser(b"k", a.snapshot.principals,
                                                                             enabled=False)))
    assert "g04" in clear
