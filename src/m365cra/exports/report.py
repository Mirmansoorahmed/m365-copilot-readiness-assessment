"""Readiness report: go / no-go per site, wave summary, findings, blast radius, plan.

Stamped with run id, rule-set version and git SHA. People are pseudonymised by
default. A partial scan is flagged at the top. Sites that were not assessed
are shown as such and are never counted as a go.
"""
from __future__ import annotations

import json

from m365cra.scoring.blast import blast_radius

DISCLAIMER = ("The score ranks remediation work. It is a prioritisation device, not ground truth. "
              "The tool is read-only and changed nothing; every action below is a proposal.")


def build_report(assessment, gate, plan, meta, pseudo, what_if=None) -> dict:
    snap = assessment.snapshot
    br = blast_radius(assessment)
    top_users = sorted(br["per_user"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    states = {}
    for a in plan:
        states[a.state] = states.get(a.state, 0) + 1
    sev = {"high": 0, "medium": 0, "low": 0}
    for f in assessment.findings:
        sev[f.severity] += 1
    return {
        "stamp": {k: meta[k] for k in ("run_id", "generated_at", "git_sha", "ruleset", "source",
                                       "label_source", "tool_version")},
        "tenant": snap.tenant, "as_of": snap.as_of,
        "scan": {"partial": snap.partial_scan, "label_import": assessment.labels.status,
                 "label_detail": assessment.labels.detail, "notes": list(snap.notes)},
        "pseudonymised": pseudo.enabled,
        "disclaimer": DISCLAIMER,
        "sites": gate["sites"], "waves": gate["waves"],
        "findings_by_severity": sev,
        "findings": [{"id": f.id, "rule": f.rule_id, "title": f.title, "site": f.site_id,
                      "target": f.target_id, "severity": f.severity, "score": f.score,
                      "sensitivity": f.sensitivity, "audience": f.audience, "modifiers": list(f.modifiers),
                      "weights": f.weights, "evidence": [pseudo.text(e) for e in f.evidence]}
                     for f in assessment.findings],
        "suppressed": [{"id": f.id, "rule": f.rule_id, "target": f.target_id} for f in assessment.suppressed],
        "blast_radius": {"per_site": br["per_site"],
                         "top_users": [{"user": pseudo.pid(u), "sensitive_items_outside_own_sites": n}
                                       for u, n in top_users]},
        "plan": {"actions": len(plan), "states": states,
                 "items": [{k: v for k, v in a.to_dict().items() if k != "history"} for a in plan]},
        "what_if": None if what_if is None else {k: what_if[k] for k in ("applied", "before", "after")},
    }


def _md_table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def render_markdown(rep: dict) -> str:
    st = rep["stamp"]
    L = [f"# Copilot readiness report: {rep['tenant']}", ""]
    if rep["scan"]["partial"]:
        L += ["> **PARTIAL SCAN.** At least one site could not be read completely. "
              "Those sites are no-go until a full re-scan finishes.", ""]
    if rep["scan"]["label_import"] != "fresh":
        L += [f"> **LABEL IMPORT {rep['scan']['label_import'].upper()}.** Sensitivity is unknown and treated "
              "as high, so every assessed site is no-go.", ""]
    L += [_md_table(["Run", "Generated (UTC)", "Rule-set", "Git SHA", "Source", "Labels"],
                    [[st["run_id"], st["generated_at"], st["ruleset"], st["git_sha"], st["source"],
                      f"{st['label_source']} ({rep['scan']['label_import']})"]]), "",
          f"Data as of {rep['as_of']}. People pseudonymised: {'yes' if rep['pseudonymised'] else 'NO'}.", "",
          rep["disclaimer"], "", "## Decision per site", ""]
    rows = []
    for sid, d in sorted(rep["sites"].items(), key=lambda kv: (kv[1]["wave"], kv[1]["name"])):
        why = "; ".join(d["reasons"]) or ("conditions: " + "; ".join(d["conditions"]) if d["conditions"] else "-")
        rows.append([d["wave"], d["name"], f"**{d['decision'].upper()}**", why])
    L += [_md_table(["Wave", "Site", "Decision", "Why"], rows), "", "## Wave summary", ""]
    L += [_md_table(["Wave", "Go", "No-go", "Not assessed", "Wave decision"],
                    [[w, v["go"], v["no_go"], v["not_assessed"], f"**{v['decision'].upper()}**"]
                     for w, v in rep["waves"].items()]), ""]
    s = rep["findings_by_severity"]
    L += [f"## Findings ({s['high']} high, {s['medium']} medium, {s['low']} low)", ""]
    L += [_md_table(["Finding", "Rule", "Site", "Target", "Severity", "Score", "Evidence"],
                    [[f["id"], f["rule"], f["site"], f["target"], f["severity"], f["score"],
                      "; ".join(f["evidence"][:2])] for f in rep["findings"]]), ""]
    if rep["suppressed"]:
        L += ["Suppressed by the exception register: " + ", ".join(f"{x['rule']} on {x['target']}"
                                                                   for x in rep["suppressed"]), ""]
    L += ["## Copilot blast radius (people outside the site's audience who can reach sensitive items)", ""]
    L += [_md_table(["Site", "Sensitive items", "Internal outside audience", "Guests outside audience",
                     "Anyone link"],
                    [[k, v["sensitive_items"], v["outside_internal"], v["outside_guests"],
                      "yes" if v["anyone_link"] else "no"] for k, v in rep["blast_radius"]["per_site"].items()]),
          ""]
    if rep["blast_radius"]["top_users"]:
        L += ["Widest individual reach (pseudonymised): " + ", ".join(
            f"{u['user']} ({u['sensitive_items_outside_own_sites']})" for u in rep["blast_radius"]["top_users"]), ""]
    L += ["## Remediation plan (proposals only)", "",
          "States: " + ", ".join(f"{k} {v}" for k, v in sorted(rep["plan"]["states"].items())), ""]
    L += [_md_table(["#", "Action", "Site", "Target", "Mechanism", "Owner", "State", "Approved by"],
                    [[a["order"], a["id"], a["site_name"], a["target_id"], a["mechanism"], a["owner"], a["state"],
                      a["approved_by"] or "-"] for a in rep["plan"]["items"]]), ""]
    if rep["what_if"]:
        wi = rep["what_if"]
        L += ["## What-if (all proposed actions applied in memory; nothing was changed)", ""]
        L += [_md_table(["Site", "Before", "After"],
                        [[k, wi["before"]["decisions"][k], wi["after"]["decisions"][k]]
                         for k in wi["before"]["decisions"]]), "",
              f"High findings {wi['before']['findings']['high']} -> {wi['after']['findings']['high']}; "
              f"medium {wi['before']['findings']['medium']} -> {wi['after']['findings']['medium']}.", ""]
    if rep["scan"]["notes"]:
        L += ["## Gaps", ""] + [f"- {n}" for n in rep["scan"]["notes"]] + [""]
    return "\n".join(L)


def write_report(rep: dict, out_dir) -> list:
    out_dir.mkdir(parents=True, exist_ok=True)
    j = out_dir / "readiness-report.json"
    m = out_dir / "readiness-report.md"
    j.write_text(json.dumps(rep, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    m.write_text(render_markdown(rep), encoding="utf-8")
    return [j, m]
