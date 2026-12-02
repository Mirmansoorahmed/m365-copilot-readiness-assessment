"""Copilot blast radius: who can reach sensitive content outside the site's audience."""
from __future__ import annotations

from m365cra.model import tier_rank
from m365cra.scoring.reachability import ANYONE, Reach

SENSITIVE_RANK = 3   # confidential and above, and unknown


def blast_radius(assessment) -> dict:
    snap = assessment.snapshot
    r = Reach(snap)
    per_site, per_user = {}, {}
    for site in snap.sites:
        if site.assessment_status != "assessed":
            continue
        intended = r.intended(site.id)
        outside, anyone, sensitive = set(), False, 0
        for item in (i for i in snap.items if i.site_id == site.id):
            lab = assessment.effective_labels[item.id]
            if tier_rank(lab.tier) < SENSITIVE_RANK:
                continue
            sensitive += 1
            m = r.markers(r.item_access(item.id))
            anyone = anyone or ANYONE in m
            reached = r.users(m) - intended
            outside |= reached
            for u in reached:
                per_user[u] = per_user.get(u, 0) + 1
        per_site[site.id] = {
            "sensitive_items": sensitive,
            "outside_internal": len([u for u in outside if u in r.internal]),
            "outside_guests": len([u for u in outside if r.is_guest(u)]),
            "anyone_link": anyone,
        }
    return {"per_site": per_site, "per_user": per_user}
