"""Remediation planner: ordered, proposed-only actions mapped to native mechanisms.

The planner reads findings and writes a plan. It holds no client, no token and
no write path: nothing here can change a permission.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

MECHANISMS = {
    "remove_eeeu": {
        "mechanism": "SharePoint Advanced Management: Restricted Content Discovery on the site, "
                     "then remove the 'Everyone except external users' grant",
        "rollback": "Re-add the EEEU grant from the exported permission list; switch RCD off",
        "owner": "site owner"},
    "replace_org_link": {
        "mechanism": "Replace the organization-wide link with a link for named people",
        "rollback": "Re-create the organization-wide link (old link URL stays in the evidence pack)",
        "owner": "site owner"},
    "remove_anonymous_link": {
        "mechanism": "Remove the anonymous link; set site sharing to 'existing guests' or stricter",
        "rollback": "Re-create the link with expiry; restore the previous sharing setting",
        "owner": "site owner"},
    "restore_inheritance": {
        "mechanism": "Restore permission inheritance on the item (site access review first)",
        "rollback": "Re-apply the unique permissions from the exported permission list",
        "owner": "site owner"},
    "remove_stale_guest": {
        "mechanism": "Entra ID access review for guest users; remove the stale guest's access",
        "rollback": "Re-invite the guest through the normal guest-sponsor process",
        "owner": "guest sponsor / IAM team"},
    "apply_label": {
        "mechanism": "Purview auto-labeling policy proposal (simulation mode first); "
                     "Copilot-scoped DLP proposal for the label",
        "rollback": "Remove the label or turn the auto-labeling policy off",
        "owner": "data owner"},
    "assign_owner": {
        "mechanism": "Assign a site owner; SAM site ownership and inactive-site policies",
        "rollback": "Not needed (ownership change only)",
        "owner": "IT workplace team (interim)"},
    "classify_item": {
        "mechanism": "Owner classifies the item; Purview default label for the library",
        "rollback": "Remove the label",
        "owner": "data owner"},
}

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class PlanAction:
    id: str
    order: int
    finding_id: str
    rule_id: str
    kind: str
    site_id: str
    site_name: str
    target_id: str
    severity: str
    score: float
    mechanism: str
    rollback: str
    owner: str
    state: str = "proposed"
    approved_by: str | None = None
    history: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def build_plan(assessment) -> list[PlanAction]:
    snap = assessment.snapshot
    sites = {s.id: s for s in snap.sites}
    rules = {r["id"]: r for r in assessment.ruleset.rules}
    ordered = sorted(assessment.findings,
                     key=lambda f: (SEVERITY_ORDER[f.severity], -f.score, sites[f.site_id].wave,
                                    f.rule_id, f.target_id))
    plan = []
    for n, f in enumerate(ordered, start=1):
        kind = rules[f.rule_id]["action"]
        m = MECHANISMS[kind]
        site = sites[f.site_id]
        owner = m["owner"]
        if owner == "site owner":
            owner = f"site owner ({site.name})" if site.owners else "IT workplace team (site has no owner)"
        plan.append(PlanAction(id=f"A-{n:02d}", order=n, finding_id=f.id, rule_id=f.rule_id, kind=kind,
                               site_id=f.site_id, site_name=site.name, target_id=f.target_id,
                               severity=f.severity, score=f.score, mechanism=m["mechanism"],
                               rollback=m["rollback"], owner=owner))
    return plan
