"""One test per fail-closed path from DESIGN.md section 6 / requirements 6.1."""
import copy
import dataclasses
import json
from pathlib import Path

import pytest

from helpers import LABELS, assess
from m365cra.cli import main
from m365cra.collector.fixtures import FixtureAdapter, load_tenant
from m365cra.collector.run import Collector
from m365cra.gate import decide
from m365cra.scoring.rules import load_ruleset


def _tenant_dir(tmp_path, mutate):
    t = copy.deepcopy(load_tenant())
    mutate(t)
    d = tmp_path / "tenant"
    d.mkdir()
    (d / "tenant.json").write_text(json.dumps(t))
    (d / "labels-purview.json").write_text(LABELS.read_text())
    return d


def test_missing_selected_grant_is_not_assessed_and_never_go(tmp_path):
    def drop_sales(t):
        next(s for s in t["sites"] if s["id"] == "site-sales")["selected_grant"] = False
    d = _tenant_dir(tmp_path, drop_sales)
    g = decide(assess(FixtureAdapter(path=d)))
    assert g["sites"]["site-sales"]["decision"] == "not assessed"
    assert g["waves"][1]["decision"] == "no-go"          # the wave cannot be a go with a hole in it


def test_missing_label_import_is_unknown_high_no_go(tmp_path):
    a = assess(labels_path=tmp_path / "does-not-exist.json")
    assert a.labels.status == "missing"
    assert all(l.is_unknown for l in a.effective_labels.values())
    g = decide(a)
    assessed = [d for d in g["sites"].values() if d["decision"] != "not assessed"]
    assert assessed and all(d["decision"] == "no-go" for d in assessed)
    r008 = [f for f in a.findings if f.rule_id == "R008"]
    assert len(r008) == len(assessed) and all(f.severity == "high" for f in r008)


def test_stale_label_import_is_unknown_high_no_go(tmp_path):
    raw = json.loads(LABELS.read_text())
    raw["exported_at"] = "2026-09-01T06:00:00Z"            # 90 days before as_of, limit is 30
    p = tmp_path / "labels.json"
    p.write_text(json.dumps(raw))
    a = assess(labels_path=p)
    assert a.labels.status == "stale"
    assert decide(a)["sites"]["site-intranet"]["decision"] == "no-go"


def test_interrupt_then_resume_from_checkpoint(tmp_path):
    cp = tmp_path / "checkpoint.json"
    with pytest.raises(KeyboardInterrupt):
        Collector(FixtureAdapter(interrupt_after=2), checkpoint=cp).run()
    done = json.loads(cp.read_text())["sites"]
    assert len(done) == 2
    resumed_adapter = FixtureAdapter()
    snap = Collector(resumed_adapter, checkpoint=cp).run()
    fresh = Collector(FixtureAdapter()).run()
    assert snap == fresh
    touched = {cid for _, cid in resumed_adapter.calls}
    assert not (touched & set(done))                       # finished sites were not read again


def test_throttled_site_sets_partial_scan_flag(tmp_path):
    cp = tmp_path / "cp.json"
    a = assess(FixtureAdapter(throttle_sites={"site-finance"}))
    assert a.snapshot.partial_scan
    g = decide(a)
    assert g["sites"]["site-finance"]["decision"] == "no-go"
    assert any("partial scan" in r for r in g["sites"]["site-finance"]["reasons"])
    # resume later without throttling: only the partial site is re-read and the flag clears
    Collector(FixtureAdapter(throttle_sites={"site-finance"}), checkpoint=cp).run()
    retry = FixtureAdapter()
    snap = Collector(retry, checkpoint=cp).run()
    assert not snap.partial_scan
    assert {cid for _, cid in retry.calls} == {"site-finance"}


def test_ruleset_version_propagates_end_to_end(tmp_path):
    out = tmp_path / "run"
    assert main(["assess", "--out", str(out), "--run-id", "t1", "--approvals", "examples/approvals.yaml"]) == 0
    stamp = load_ruleset().stamp
    run = json.loads((out / "run.json").read_text())
    rep = json.loads((out / "readiness-report.json").read_text())
    events = json.loads((out / "handoff" / "siem" / "events-t1.json").read_text())
    sn = json.loads((out / "handoff" / "servicenow" / "change_requests.json").read_text())
    assert run["meta"]["ruleset"] == rep["stamp"]["ruleset"] == stamp
    assert {e["RuleSetVersion"] for e in events} == {stamp}
    assert {c["u_ruleset"] for c in sn["change_requests"]} == {stamp}


def test_cli_fail_closed_drill(tmp_path, capsys):
    out = tmp_path / "drill"
    rc = main(["assess", "--out", str(out), "--run-id", "drill", "--approvals", "examples/approvals.yaml",
               "--simulate-throttle", "site-sales", "--servicenow-down", "--siem-down"])
    assert rc == 0
    text = capsys.readouterr().out
    assert "PARTIAL" in text and "QUEUED" in text and "BUFFERED" in text
    run = json.loads((out / "run.json").read_text())
    assert run["sites"]["Sales"] == "no-go" and run["waves"]["1"] == "no-go"
    assert run["servicenow"]["advanced"] == []                 # approved stays approved, nothing exported
    assert run["plan_states"].get("exported") is None
    assert (out / "state" / "siem-buffer.jsonl").exists()
    assert "PARTIAL SCAN" in (out / "readiness-report.md").read_text()


def test_readme_names_all_four_spofs():
    text = (Path(__file__).resolve().parents[1] / "README.md").read_text().lower()
    for spof in ("single app registration / certificate", "single collector run", "scoring engine",
                 "single approver"):
        assert spof in text


def test_operations_doc_names_spofs_and_runbook():
    text = (Path(__file__).resolve().parents[1] / "docs" / "operations.md").read_text()
    for spof in ("Single app registration / certificate", "Single collector run", "Scoring engine",
                 "Single approver"):
        assert spof in text
    assert "## Runbook: app registration and certificate" in text
    assert "Rotation" in text and "Recovery" in text


def test_cli_retry_resumes_from_drill_checkpoint(tmp_path, capsys):
    drill = tmp_path / "drill"
    main(["assess", "--out", str(drill), "--run-id", "d1", "--simulate-throttle", "site-sales", "--siem-down"])
    capsys.readouterr()
    main(["assess", "--out", str(tmp_path / "retry"), "--run-id", "d2", "--checkpoint",
          str(drill / "checkpoint.json"), "--state-dir", str(drill / "state")])
    run = json.loads((tmp_path / "retry" / "run.json").read_text())
    assert run["collector"]["read"] == ["site-sales"] and len(run["collector"]["from_checkpoint"]) == 5
    assert not run["partial_scan"] and run["siem"]["flushed_from_buffer"] > 0


def test_retry_clears_stale_servicenow_queue(tmp_path):
    """Regression: queued files from a failed run must not survive a later successful delivery."""
    drill = tmp_path / "drill"
    main(["assess", "--out", str(drill), "--run-id", "q1", "--servicenow-down"])
    queue = drill / "state" / "servicenow-queue"
    assert (queue / "change_requests.csv").exists()
    main(["assess", "--out", str(tmp_path / "retry"), "--run-id", "q2", "--state-dir", str(drill / "state")])
    run = json.loads((tmp_path / "retry" / "run.json").read_text())
    assert run["servicenow"]["delivered"]
    assert sorted(run["servicenow"]["cleared_from_queue"]) == ["change_requests.csv", "change_requests.json"]
    assert not any(queue.iterdir())
