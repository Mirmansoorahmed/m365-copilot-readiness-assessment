"""Approval state machine. A named human approves; nothing is auto-approved.

proposed -> approved (named approver) -> exported -> verified (re-scan)
proposed -> blocked   (no approver available)   blocked -> approved (deputy decides later)
proposed|blocked -> rejected
"""
from __future__ import annotations

from dataclasses import dataclass

TRANSITIONS = {
    "proposed": {"approved", "blocked", "rejected"},
    "blocked": {"approved", "rejected"},
    "approved": {"exported"},
    "exported": {"verified"},
    "rejected": set(),
    "verified": set(),
}


class InvalidTransition(ValueError):
    pass


def move(action, new_state: str, note: str, approver: str | None = None):
    if new_state not in TRANSITIONS[action.state]:
        raise InvalidTransition(f"{action.id}: {action.state} -> {new_state} is not allowed")
    if new_state == "approved" and not approver:
        raise InvalidTransition(f"{action.id}: approval needs a named approver")
    action.history.append({"from": action.state, "to": new_state, "note": note})
    action.state = new_state
    if approver:
        action.approved_by = approver


@dataclass
class Roster:
    primary: str | None = None
    deputy: str | None = None
    primary_available: bool = True
    deputy_available: bool = True

    def available(self) -> list[str]:
        out = []
        if self.primary and self.primary_available:
            out.append(self.primary)
        if self.deputy and self.deputy_available:
            out.append(self.deputy)
        return out


def apply_decisions(plan, roster: Roster | None, decisions=()) -> list[str]:
    """Apply recorded human decisions. Returns notes about refused decisions."""
    notes = []
    approvers = roster.available() if roster else []
    by_id = {a.id: a for a in plan}
    by_id.update({a.finding_id: a for a in plan})
    if not approvers:
        for a in plan:
            if a.state == "proposed":
                move(a, "blocked", "no approver available: nothing is auto-approved")
    for d in decisions:
        a = by_id.get(d.get("action_id") or d.get("finding_id"))
        who = (d.get("approver") or "").strip()
        if a is None:
            notes.append(f"decision for unknown action {d.get('action_id') or d.get('finding_id')!r} ignored")
            continue
        if who not in approvers:
            notes.append(f"{a.id}: decision by {who or 'nobody'!r} refused (not an available named approver)")
            continue
        if d.get("decision") == "approve":
            move(a, "approved", f"approved by {who}", approver=who)
        elif d.get("decision") == "reject":
            move(a, "rejected", f"rejected by {who}: {d.get('reason', '')}")
    return notes


def verify(plan, rescan_finding_ids) -> None:
    """Mark exported actions verified when a later scan no longer shows their finding."""
    current = set(rescan_finding_ids)
    for a in plan:
        if a.state == "exported" and a.finding_id not in current:
            move(a, "verified", "finding absent in re-scan")
