"""Sentinel-style JSON events for the SIEM. Buffer locally when ingest is down."""
from __future__ import annotations

import json
from pathlib import Path


SEVERITY = {"high": "High", "medium": "Medium", "low": "Low"}


def build_events(assessment, gate, meta, pseudo) -> list[dict]:
    base = {"TimeGenerated": meta["generated_at"], "EventVendor": "Northwind Advisory",
            "EventProduct": "M365 Copilot Readiness Assessment", "EventSchemaVersion": "0.1",
            "RunId": meta["run_id"], "RuleSetVersion": meta["ruleset"], "GitSha": meta["git_sha"]}
    sites = {s.id: s.name for s in assessment.snapshot.sites}
    events = [dict(base, EventType="ScanCompleted", EventSeverity="Informational",
                   EventResult="Partial" if gate["partial_scan"] else "Success",
                   LabelImportStatus=gate["label_status"],
                   SitesAssessed=sum(1 for d in gate["sites"].values() if d["decision"] != "not assessed"),
                   SitesNotAssessed=sum(1 for d in gate["sites"].values() if d["decision"] == "not assessed"),
                   FindingCount=len(assessment.findings))]
    for f in assessment.findings:
        events.append(dict(base, EventType="ExposureFinding", EventSeverity=SEVERITY[f.severity],
                           FindingId=f.id, RuleId=f.rule_id, SiteName=sites[f.site_id], TargetId=f.target_id,
                           Score=f.score, Sensitivity=f.sensitivity, Audience=f.audience,
                           Evidence=[pseudo.text(e) for e in f.evidence]))
    for sid, d in gate["sites"].items():
        events.append(dict(base, EventType="ReadinessDecision",
                           EventSeverity="Informational" if d["decision"] == "go" else "Medium",
                           SiteName=d["name"], Wave=d["wave"], Decision=d["decision"],
                           Reasons=[pseudo.text(r) for r in d["reasons"]]))
    return events


def export_siem(events, ingest_dir, buffer_file: Path, available=True) -> dict:
    """Deliver events (plus anything buffered earlier) or append them to the local buffer."""
    pending = []
    if buffer_file.exists():
        pending = [json.loads(l) for l in buffer_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    if available and ingest_dir is not None:
        batch = pending + events
        target = Path(ingest_dir)
        try:
            target.mkdir(parents=True, exist_ok=True)
            out = target / f"events-{events[0]['RunId']}.json"
            out.write_text(json.dumps(batch, indent=2) + "\n", encoding="utf-8")
            if buffer_file.exists():
                buffer_file.unlink()
            return {"delivered": True, "events": len(batch), "flushed_from_buffer": len(pending),
                    "path": str(out)}
        except OSError:
            pass
    buffer_file.parent.mkdir(parents=True, exist_ok=True)
    with buffer_file.open("a", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e, sort_keys=True) + "\n")
    return {"delivered": False, "events": len(events), "buffered_total": len(pending) + len(events),
            "path": str(buffer_file)}
