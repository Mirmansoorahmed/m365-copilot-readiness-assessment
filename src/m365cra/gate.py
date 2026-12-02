"""Go / no-go gate per site and per rollout wave. Fails closed."""
from __future__ import annotations

GO, NO_GO, NOT_ASSESSED = "go", "no-go", "not assessed"


def decide(assessment) -> dict:
    snap = assessment.snapshot
    by_site = {}
    for f in assessment.findings:
        by_site.setdefault(f.site_id, []).append(f)
    sites = {}
    for s in snap.sites:
        reasons, conditions = [], []
        if s.assessment_status == "not_assessed":
            sites[s.id] = {"name": s.name, "wave": s.wave, "decision": NOT_ASSESSED,
                           "reasons": ["no read grant for this site: it was not assessed and cannot be a go"],
                           "conditions": []}
            continue
        if s.assessment_status == "partial":
            reasons.append("partial scan: the collector could not finish this site")
        if assessment.labels.status != "fresh":
            reasons.append(f"label import {assessment.labels.status}: sensitivity unknown = high")
        for f in by_site.get(s.id, []):
            if f.severity == "high":
                reasons.append(f"{f.rule_id} high ({f.score}) on {f.target_id}")
            else:
                conditions.append(f"{f.rule_id} {f.severity} ({f.score}) on {f.target_id}")
        sites[s.id] = {"name": s.name, "wave": s.wave, "decision": NO_GO if reasons else GO,
                       "reasons": reasons, "conditions": conditions}
    waves = {}
    for sid, d in sites.items():
        w = waves.setdefault(d["wave"], {"sites": [], "go": 0, "no_go": 0, "not_assessed": 0})
        w["sites"].append(sid)
        w[{"go": "go", "no-go": "no_go", "not assessed": "not_assessed"}[d["decision"]]] += 1
    for w in waves.values():
        w["decision"] = GO if w["go"] == len(w["sites"]) else NO_GO
    return {"sites": sites, "waves": dict(sorted(waves.items())),
            "partial_scan": snap.partial_scan, "label_status": assessment.labels.status}
