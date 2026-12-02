"""End-to-end assessment run: collect -> classify -> score -> plan -> approve -> export -> report."""
from __future__ import annotations

import dataclasses
import json
import os
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml

from m365cra import __version__
from m365cra.audit import AuditLog
from m365cra.classify.labels import load_purview_export
from m365cra.collector.run import Collector
from m365cra.exports.pseudo import Pseudonymiser
from m365cra.exports.report import build_report, write_report
from m365cra.exports.servicenow import export_servicenow
from m365cra.exports.siem import build_events, export_siem
from m365cra.gate import decide
from m365cra.plan.approval import Roster, apply_decisions
from m365cra.plan.planner import build_plan
from m365cra.scoring.engine import Engine
from m365cra.scoring.rules import DEFAULT_RULESET, load_ruleset
from m365cra.scoring.whatif import what_if


def git_sha(cwd=None) -> str:
    if os.environ.get("M365CRA_GIT_SHA"):
        return os.environ["M365CRA_GIT_SHA"]
    try:
        sha = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=cwd, capture_output=True,
                             text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=cwd,
                               capture_output=True, text=True).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


@dataclass
class Options:
    out: Path
    adapter: object
    labels_path: Path | None = None
    label_pack: Path | None = None
    label_source: str = "import"
    ruleset: str = DEFAULT_RULESET
    approvals: Path | None = None
    exceptions: Path | None = None
    whatif: bool = True
    run_id: str | None = None
    checkpoint: Path | None = None
    servicenow_outbox: Path | None = None
    siem_ingest: Path | None = None
    servicenow_available: bool = True
    siem_available: bool = True
    pseudonymise: bool = True
    state_dir: Path | None = None
    extra_meta: dict = field(default_factory=dict)


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_labels(opts: Options, as_of: str, max_age: int, adapter=None):
    if opts.label_pack is not None:
        from m365cra.adapters.dg_labelpack import load_label_pack
        return load_label_pack(opts.label_pack, as_of, max_age)
    if opts.label_source == "graph-extract":
        from m365cra.collector.graph import labels_from_adapter
        return labels_from_adapter(adapter)
    return load_purview_export(opts.labels_path, as_of, max_age)


def run(opts: Options) -> dict:
    generated = _now()
    run_id = opts.run_id or "run-" + generated.replace("-", "").replace(":", "").rstrip("Z")
    out = Path(opts.out)
    out.mkdir(parents=True, exist_ok=True)
    state = Path(opts.state_dir or out / "state")
    audit = AuditLog(out / "audit.jsonl", clock=_now)
    rs = load_ruleset(opts.ruleset)
    meta = {"run_id": run_id, "generated_at": generated, "git_sha": git_sha(), "ruleset": rs.stamp,
            "source": getattr(opts.adapter, "name", "unknown"),
            "label_source": "dg-label-pack" if opts.label_pack else opts.label_source,
            "tool_version": __version__, **opts.extra_meta}
    audit.append("run_start", **meta)

    collector = Collector(opts.adapter, checkpoint=opts.checkpoint or out / "checkpoint.json", audit=audit)
    snap = collector.run()
    labels = load_labels(opts, snap.as_of, rs.limits["label_max_age_days"], opts.adapter)
    audit.append("labels", status=labels.status, detail=labels.detail)

    exceptions = yaml.safe_load(Path(opts.exceptions).read_text()) if opts.exceptions else []
    engine = Engine(rs, exceptions or [])
    assessment = engine.assess(snap, labels)
    gate = decide(assessment)
    plan = build_plan(assessment)

    roster, decisions = None, []
    if opts.approvals:
        raw = yaml.safe_load(Path(opts.approvals).read_text()) or {}
        if raw.get("roster"):
            roster = Roster(**raw["roster"])
        decisions = raw.get("decisions", [])
    refused = apply_decisions(plan, roster, decisions)
    for a in plan:
        if a.state in ("approved", "blocked"):
            audit.append("approval", action=a.id, finding=a.finding_id, state=a.state, approver=a.approved_by)
    for note in refused:
        audit.append("approval_refused", note=note)

    wi = what_if(engine, assessment, plan) if opts.whatif else None

    sn = export_servicenow(plan, meta, opts.servicenow_outbox or out / "handoff" / "servicenow",
                           state / "servicenow-queue", opts.servicenow_available)
    audit.append("export_servicenow", **{k: v for k, v in sn.items() if k != "advanced"},
                 advanced=sn["advanced"])
    pseudo = Pseudonymiser(os.environ.get("M365CRA_PSEUDONYM_KEY", "").encode() or os.urandom(32),
                           snap.principals, enabled=opts.pseudonymise)
    events = build_events(assessment, gate, meta, pseudo)
    siem = export_siem(events, opts.siem_ingest or out / "handoff" / "siem", state / "siem-buffer.jsonl",
                       opts.siem_available)
    audit.append("export_siem", **siem)

    rep = build_report(assessment, gate, plan, meta, pseudo, wi)
    write_report(rep, out)
    (out / "plan.json").write_text(json.dumps([a.to_dict() for a in plan], indent=2) + "\n")
    (out / "findings.json").write_text(json.dumps(rep["findings"], indent=2) + "\n")
    summary = {
        "meta": meta, "partial_scan": snap.partial_scan,
        "collector": {"read": collector.read, "from_checkpoint": collector.resumed}, "label_status": labels.status,
        "sites": {d["name"]: d["decision"] for d in gate["sites"].values()},
        "waves": {w: v["decision"] for w, v in gate["waves"].items()},
        "findings": rep["findings_by_severity"], "suppressed": len(assessment.suppressed),
        "plan_states": rep["plan"]["states"], "refused_decisions": refused,
        "servicenow": {k: sn[k] for k in ("delivered", "records", "tasks", "advanced", "cleared_from_queue")},
        "siem": {k: v for k, v in siem.items() if k != "path"},
        "what_if": None if wi is None else {"high_before": wi["before"]["findings"]["high"],
                                            "high_after": wi["after"]["findings"]["high"],
                                            "after": wi["after"]["decisions"]},
    }
    (out / "run.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")
    audit.append("run_end", findings=len(assessment.findings), plan_actions=len(plan))
    return summary
