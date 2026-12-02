"""ServiceNow change request / change task export as CSV and JSON files.

No live ticket API in v1. Files go to a hand-off folder (for example an
import-set drop). If that is unavailable, they are queued locally and the
plan does not advance: approved actions stay approved, nothing is 'exported'.
"""
from __future__ import annotations

import csv
import io
import json

from m365cra.exports.handoff import deliver
from m365cra.plan.approval import move

CSV_FIELDS = ["u_action_id", "short_description", "description", "type", "category", "cmdb_ci",
              "assignment_group", "risk", "impact", "approval", "u_approved_by", "backout_plan",
              "u_rule_id", "u_finding_id", "u_score", "u_run_id", "u_ruleset"]
RISK = {"high": "High", "medium": "Moderate", "low": "Low"}


def change_records(plan, meta) -> tuple[list, list]:
    changes, tasks = [], []
    for a in plan:
        if a.state == "rejected":
            continue
        changes.append({
            "u_action_id": a.id,
            "short_description": f"[Copilot readiness] {a.rule_id} on {a.site_name}: {a.kind.replace('_', ' ')}",
            "description": f"{a.mechanism}. Target: {a.target_id}. Proposed by the readiness assessment; "
                           f"read-only tool, the change is carried out by the owner.",
            "type": "normal", "category": "Microsoft 365", "cmdb_ci": f"SharePoint site: {a.site_name}",
            "assignment_group": a.owner, "risk": RISK[a.severity], "impact": "3 - Low",
            "approval": "approved" if a.state == "approved" else "requested",
            "u_approved_by": a.approved_by or "", "backout_plan": a.rollback, "u_rule_id": a.rule_id,
            "u_finding_id": a.finding_id, "u_score": a.score, "u_run_id": meta["run_id"],
            "u_ruleset": meta["ruleset"],
        })
        tasks += [
            {"change_request": a.id, "order": 1, "short_description": f"Implement: {a.mechanism}",
             "assignment_group": a.owner},
            {"change_request": a.id, "order": 2, "short_description": "Re-scan and attach the evidence",
             "assignment_group": "Copilot readiness team"},
        ]
    return changes, tasks


def export_servicenow(plan, meta, outbox, queue, available=True) -> dict:
    changes, tasks = change_records(plan, meta)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(changes)
    files = {"change_requests.csv": buf.getvalue(),
             "change_requests.json": json.dumps({"run_id": meta["run_id"], "change_requests": changes,
                                                 "change_tasks": tasks}, indent=2) + "\n"}
    res = deliver(files, outbox, queue, available)
    advanced = []
    if res["delivered"]:
        for a in plan:
            if a.state == "approved":
                move(a, "exported", f"change request file written to {res['path']}")
                advanced.append(a.id)
    res.update({"records": len(changes), "tasks": len(tasks), "advanced": advanced})
    return res
