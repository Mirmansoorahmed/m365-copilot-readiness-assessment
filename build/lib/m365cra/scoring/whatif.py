"""What-if: apply proposed actions to an in-memory copy and re-score.

Source objects are frozen dataclasses; this module only builds new tuples.
The input snapshot and label set are never modified.
"""
from __future__ import annotations

import copy
import dataclasses

from m365cra.gate import decide
from m365cra.model import Owner
from m365cra.scoring.blast import blast_radius


def apply_actions(snap, labels, actions):
    grants, links, items, sites = list(snap.grants), list(snap.links), list(snap.items), list(snap.sites)
    new_labels = copy.deepcopy(labels)
    item_ids = {i.id for i in items}
    for a in actions:
        t = a.target_id
        if a.kind == "remove_eeeu":
            grants = [g for g in grants if not (g.principal_id == "eeeu" and g.target_id == t)]
        elif a.kind == "replace_org_link":
            links = [dataclasses.replace(l, scope="users") if (l.target_id == t and l.scope == "organization")
                     else l for l in links]
        elif a.kind == "remove_anonymous_link":
            links = [l for l in links if not (l.target_id == t and l.scope == "anonymous")]
        elif a.kind == "restore_inheritance":
            items = [dataclasses.replace(i, unique_permissions=False) if i.id == t else i for i in items]
            grants = [g for g in grants if g.target_id != t]
        elif a.kind == "remove_stale_guest":
            guests = {p.id for p in snap.principals if p.kind == "guest"}
            grants = [g for g in grants if not (g.target_id == t and g.principal_id in guests)]
        elif a.kind in ("apply_label", "classify_item") and t in item_ids:
            new_labels.item_labels[t] = "lbl-confidential"
        elif a.kind == "assign_owner":
            sites = [dataclasses.replace(s, owners=s.owners + (Owner("owner-to-be-named"),),
                                         last_activity=snap.as_of) if s.id == t else s for s in sites]
    new = dataclasses.replace(snap, grants=tuple(grants), links=tuple(links), items=tuple(items),
                              sites=tuple(sites))
    return new, new_labels


def what_if(engine, assessment, actions) -> dict:
    snap2, labels2 = apply_actions(assessment.snapshot, assessment.labels, actions)
    after = engine.assess(snap2, labels2)

    def summary(a):
        sev = {"high": 0, "medium": 0, "low": 0}
        for f in a.findings:
            sev[f.severity] += 1
        g = decide(a)
        return {"findings": sev, "decisions": {k: v["decision"] for k, v in g["sites"].items()},
                "blast": blast_radius(a)["per_site"]}

    return {"applied": [a.id for a in actions], "before": summary(assessment), "after": summary(after),
            "after_assessment": after}
