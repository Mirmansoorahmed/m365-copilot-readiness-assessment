import ast
import dataclasses
import json
from pathlib import Path

import pytest

from helpers import assess
from m365cra.gate import decide
from m365cra.plan.approval import InvalidTransition, Roster, apply_decisions, move, verify
from m365cra.plan.planner import MECHANISMS, SEVERITY_ORDER, build_plan
from m365cra.scoring.engine import Engine
from m365cra.scoring.whatif import what_if

SRC = Path(__file__).resolve().parents[1] / "src" / "m365cra"


@pytest.fixture()
def result():
    return assess()


def test_plan_is_ordered_and_complete(result):
    plan = build_plan(result)
    assert len(plan) == len(result.findings)
    keys = [(SEVERITY_ORDER[a.severity], -a.score) for a in plan]
    assert keys == sorted(keys)
    assert [a.order for a in plan] == list(range(1, len(plan) + 1))
    for a in plan:
        assert a.owner and a.rollback and a.mechanism and a.state == "proposed" and a.approved_by is None


def test_every_rule_maps_to_a_native_mechanism(result):
    for rule in result.ruleset.rules:
        assert rule["action"] in MECHANISMS
    kinds = {a.kind for a in build_plan(result)}
    assert {"remove_eeeu", "replace_org_link", "remove_anonymous_link", "restore_inheritance",
            "remove_stale_guest", "apply_label", "assign_owner"} <= kinds
    assert "Restricted Content Discovery" in MECHANISMS["remove_eeeu"]["mechanism"]


def test_approver_absent_blocks_everything(result):
    plan = build_plan(result)
    notes = apply_decisions(plan, None, [{"action_id": "A-01", "approver": "anyone", "decision": "approve"}])
    assert all(a.state == "blocked" for a in plan)
    assert notes and "refused" in notes[0]
    plan2 = build_plan(result)
    apply_decisions(plan2, Roster("CISO", "Head of IT", primary_available=False, deputy_available=False))
    assert all(a.state == "blocked" for a in plan2)


def test_named_approver_is_recorded(result):
    plan = build_plan(result)
    apply_decisions(plan, Roster("CISO (role)"), [{"action_id": "A-01", "approver": "CISO (role)",
                                                   "decision": "approve"}])
    a = plan[0]
    assert a.state == "approved" and a.approved_by == "CISO (role)"
    assert all(x.state == "proposed" for x in plan[1:])           # not auto-approved


def test_deputy_can_approve_when_primary_absent(result):
    plan = build_plan(result)
    roster = Roster("CISO (role)", "Head of IT (role)", primary_available=False)
    notes = apply_decisions(plan, roster, [
        {"action_id": "A-01", "approver": "CISO (role)", "decision": "approve"},
        {"action_id": "A-02", "approver": "Head of IT (role)", "decision": "approve"}])
    assert plan[0].state == "proposed" and "refused" in notes[0]
    assert plan[1].state == "approved" and plan[1].approved_by == "Head of IT (role)"


def test_state_machine_rejects_shortcuts(result):
    a = build_plan(result)[0]
    with pytest.raises(InvalidTransition):
        move(a, "exported", "skip approval")
    with pytest.raises(InvalidTransition):
        move(a, "approved", "no name")
    move(a, "approved", "ok", approver="CISO")
    move(a, "exported", "file written")
    verify([a], rescan_finding_ids=[])
    assert a.state == "verified"


def _snapshot_bytes(a):
    s = a.snapshot
    return json.dumps(dataclasses.asdict(s), sort_keys=True, default=str) + json.dumps(
        {"items": a.labels.item_labels, "sites": a.labels.container_labels}, sort_keys=True)


def test_what_if_is_pure_and_reduces_exposure(result):
    before = _snapshot_bytes(result)
    plan = build_plan(result)
    wi = what_if(Engine(result.ruleset), result, plan)
    assert _snapshot_bytes(result) == before                       # inputs unchanged
    assert wi["before"]["findings"]["high"] > 0
    assert wi["after"]["findings"]["high"] == 0
    assert wi["before"]["decisions"]["site-hr"] == "no-go"
    assert wi["after"]["decisions"]["site-hr"] == "go"
    assert wi["after"]["decisions"]["site-works-council"] == "not assessed"   # never becomes a go
    assert (wi["after"]["blast"]["site-hr"]["outside_internal"]
            < wi["before"]["blast"]["site-hr"]["outside_internal"])


def test_no_write_call_path_exists():
    """Static check: outside the HTTP guard no code calls a write verb or names one."""
    write_attrs = {"put", "patch", "delete", "post"}
    write_words = {"PUT", "PATCH", "DELETE", "POST", "MERGE"}
    for py in SRC.rglob("*.py"):
        if py.parts[-2:] == ("http", "guard.py"):
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in write_attrs, f"{py.name}: .{node.func.attr}()"
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if py.name == "graph.py" and node.value == "POST":
                    continue    # read-type POSTs ($batch of GETs) are checked by the guard
                assert node.value not in write_words, f"{py.name}: literal {node.value}"


def test_gate_partial_and_label_failures_are_no_go(result):
    g = decide(result)
    assert g["sites"]["site-intranet"]["decision"] == "go"
    assert g["sites"]["site-sales"]["decision"] == "go" and g["sites"]["site-sales"]["conditions"]
    assert g["sites"]["site-works-council"]["decision"] == "not assessed"
    assert g["waves"][3]["decision"] == "no-go"
