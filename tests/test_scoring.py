import json

import pytest

from helpers import LABELS, TRUTH, assess
from m365cra.collector.fixtures import FixtureAdapter
from m365cra.collector.run import Collector
from m365cra.model import Snapshot
from m365cra.scoring.blast import blast_radius
from m365cra.scoring.reachability import ALL_INTERNAL, ANYONE, Reach
from m365cra.scoring.rules import load_ruleset


@pytest.fixture(scope="module")
def result():
    return assess()


@pytest.fixture(scope="module")
def reach():
    return Reach(Collector(FixtureAdapter()).run())


def test_nested_group_expansion(reach):
    sales = reach.expand("grp-sales")              # grp-sales -> grp-sales-dach -> grp-sales-key-accounts
    key_accounts = reach.expand("grp-sales-key-accounts")
    assert key_accounts and key_accounts <= sales
    assert len(sales) == 16
    assert reach.expand("grp-finance") == reach.expand("grp-finance-ap") | reach.expand("grp-finance-controlling")


def test_eeeu_and_anonymous_mapping(reach):
    assert reach.expand("eeeu") == {ALL_INTERNAL}
    assert reach.expand("anonymous") == {ANYONE}
    assert reach.users({ALL_INTERNAL}) == reach.internal
    acc = reach.item_access("it-finance-payment-run")
    assert reach.audience(acc) == "anonymous"


def test_group_cycle_does_not_loop():
    from m365cra.model import Principal
    snap = Snapshot("t", "2026-11-30", (), (), (
        Principal("a", "group", members=("b",)), Principal("b", "group", members=("a", "u1")),
        Principal("u1", "user")), (), ())
    assert Reach(snap).expand("a") == {"u1"}


def test_broken_inheritance_detection(reach):
    acc = reach.item_access("it-finance-budget-sales")
    assert {a.path for a in acc} == {"direct_grant"}           # site grants not inherited
    assert all(a.path == "inherited_grant" for a in reach.item_access("it-finance-01"))


def _pairs(findings):
    return {(f.rule_id, f.target_id) for f in findings}


def test_precision_recall_against_ground_truth(result):
    expected = {(r["rule_id"], r["target_id"]) for r in TRUTH["expected_findings"]}
    got = _pairs(result.findings)
    rules = {r for r, _ in expected}
    for rule in rules:
        exp_r = {p for p in expected if p[0] == rule}
        got_r = {p for p in got if p[0] == rule}
        tp = len(exp_r & got_r)
        assert tp / len(got_r) == 1.0, f"{rule} precision"
        assert tp / len(exp_r) == 1.0, f"{rule} recall"
    assert got == expected


def test_decoys_do_not_fire(result):
    got = _pairs(result.findings)
    for d in TRUTH["decoys"]:
        assert (d["rule_id"], d["target_id"]) not in got, d["note"]


def test_every_finding_is_explainable(result):
    rs = load_ruleset()
    for f in result.findings:
        assert f.rule_id in {r["id"] for r in rs.rules}
        assert f.evidence and all(isinstance(e, str) and e for e in f.evidence)
        w = f.weights
        product = (list(w["sensitivity"].values())[0] * list(w["audience"].values())[0]
                   * list(w["reachability"].values())[0])
        for m in w["modifiers"].values():
            product *= m
        assert round(product, 2) == f.score
        assert set(w["modifiers"]) == set(f.modifiers)


def test_ruleset_version_is_pinned(result):
    assert result.ruleset.stamp == "northwind@1.0.0"


def test_unknown_sensitivity_is_high(result):
    f = next(f for f in result.findings if f.target_id == "it-research-scratch")
    assert f.rule_id == "R008" and f.sensitivity == "unknown" and f.severity == "high"
    assert result.effective_labels["it-research-scratch"].rank == 4


def test_exception_register_needs_owner_reason_and_expiry():
    exc = [{"rule_id": "R002", "target_id": "it-sales-partner-faq", "owner": "Sales lead",
            "reason": "partner FAQ is meant for all staff", "expires": "2027-03-31"}]
    a = assess(exceptions=exc)
    assert ("R002", "it-sales-partner-faq") in _pairs(a.suppressed)
    assert ("R002", "it-sales-partner-faq") not in _pairs(a.findings)
    expired = [dict(exc[0], expires="2026-10-01")]
    assert ("R002", "it-sales-partner-faq") in _pairs(assess(exceptions=expired).findings)
    no_owner = [dict(exc[0], owner="")]
    assert ("R002", "it-sales-partner-faq") in _pairs(assess(exceptions=no_owner).findings)


def test_blast_radius_aggregation(result):
    br = blast_radius(result)
    hr = br["per_site"]["site-hr"]
    reach = Reach(result.snapshot)
    # EEEU on the salary file: every internal user outside HR can reach it
    assert hr["outside_internal"] == len(reach.internal - reach.intended("site-hr"))
    assert br["per_site"]["site-finance"]["anyone_link"] is True
    assert br["per_site"]["site-intranet"]["sensitive_items"] == 0
    assert all(v >= 1 for v in br["per_user"].values())
