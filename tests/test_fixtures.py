import json
from pathlib import Path

import pytest

from conformance import check_adapter
from m365cra.classify.sit import iban_valid, make_iban, sit_hints, taxid_check_digit, taxid_valid
from m365cra.collector.fixtures import REPO_FIXTURES, FixtureAdapter
from m365cra.collector.run import Collector
from m365cra.fixtures.generator import dumps, generate


def test_same_seed_is_byte_stable():
    a = {k: dumps(v) for k, v in generate(7).items()}
    b = {k: dumps(v) for k, v in generate(7).items()}
    assert a == b
    assert dumps(generate(8)["tenant.json"]) != a["tenant.json"]


def test_committed_fixtures_match_the_generator():
    for name, obj in generate(7).items():
        assert (REPO_FIXTURES / name).read_text(encoding="utf-8") == dumps(obj), name


def test_ground_truth_manifest_present_and_well_formed():
    gt = json.loads((REPO_FIXTURES / "ground-truth.json").read_text())
    tenant = json.loads((REPO_FIXTURES / "tenant.json").read_text())
    targets = {i["id"] for i in tenant["items"]} | {s["id"] for s in tenant["sites"]}
    assert gt["expected_findings"] and gt["decoys"]
    for row in gt["expected_findings"] + gt["decoys"]:
        assert set(row) == {"rule_id", "target_id", "note"}
        assert row["rule_id"].startswith("R") and row["target_id"] in targets
    kinds = {r["rule_id"] for r in gt["expected_findings"]}
    assert kinds == {"R001", "R002", "R003", "R004", "R005", "R006", "R007", "R008"}


def test_fixture_adapter_conforms():
    check_adapter(FixtureAdapter())


def test_offline_collector_smoke():
    snap = Collector(FixtureAdapter()).run()
    status = {s.id: s.assessment_status for s in snap.sites}
    assert status["site-works-council"] == "not_assessed"
    assert sum(v == "assessed" for v in status.values()) == 5
    assert not snap.partial_scan and snap.items and snap.grants


def test_sit_checksums():
    iban = make_iban("370400440532013000")
    assert iban == "DE89370400440532013000" and iban_valid(iban)   # well-known test IBAN
    assert not iban_valid("DE88370400440532013000")
    assert taxid_valid("86095742719")                               # published BZSt sample
    assert not taxid_valid("86095742718")
    assert taxid_check_digit("8609574271") == 9


def test_sit_hints_on_planted_items():
    t = generate(7)["tenant.json"]
    by_id = {i["id"]: i for i in t["items"]}
    assert sit_hints(by_id["it-finance-supplier-bank"]["text_sample"])
    assert sit_hints(by_id["it-hr-master-export"]["text_sample"])
    assert sit_hints(by_id["it-sales-refunds"]["text_sample"]) == ()     # checksum fails
    assert sit_hints(by_id["it-research-scratch"]["text_sample"]) == ()


def test_default_run_works_without_the_repo_fixture_folder(tmp_path, monkeypatch):
    """Regression: after a plain `pip install .` the committed folder is absent."""
    from m365cra.cli import main
    from m365cra.collector import fixtures as fx
    monkeypatch.setattr(fx, "REPO_FIXTURES", tmp_path / "nowhere")
    out = tmp_path / "run"
    assert main(["assess", "--out", str(out), "--run-id", "pkg"]) == 0
    run = json.loads((out / "run.json").read_text())
    assert run["label_status"] == "fresh"
    assert run["findings"] == {"high": 9, "medium": 2, "low": 0}
    for name, obj in generate(7).items():
        assert (out / "fixtures" / name).read_text() == dumps(obj)
