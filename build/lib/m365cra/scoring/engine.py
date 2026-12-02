"""Explainable exposure scoring.

Every finding records the rule id, the evidence lines that triggered it and
the exact weights multiplied into its score. The score orders the work; it is
not ground truth.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date

from m365cra.classify.labels import LabelSet
from m365cra.model import UNKNOWN, Finding, Label, Snapshot, tier_rank
from m365cra.scoring.reachability import ALL_INTERNAL, ANYONE, Reach
from m365cra.scoring.rules import RuleSet

AUDIENCE_ORDER = ["named_users", "department_group", "external_guest", "all_internal", "anonymous"]


def _days(a: str | None, b: str) -> int | None:
    if not a:
        return None
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def finding_id(rule_id: str, target_id: str) -> str:
    return "F-" + hashlib.sha1(f"{rule_id}|{target_id}".encode()).hexdigest()[:8]


@dataclass
class Assessment:
    snapshot: Snapshot
    ruleset: RuleSet
    labels: LabelSet
    findings: list = field(default_factory=list)
    suppressed: list = field(default_factory=list)
    effective_labels: dict = field(default_factory=dict)   # item id -> Label
    sit: dict = field(default_factory=dict)                # item id -> hints


class Engine:
    def __init__(self, ruleset: RuleSet, exceptions=()):
        self.rs = ruleset
        self.exceptions = list(exceptions)

    # ------------------------------------------------------------ helpers
    def _score(self, tier, audience, path, modifiers):
        w = self.rs.weights
        sens = w["sensitivity"][tier]
        aud = w["audience"][audience]
        reach = w["reachability"][path]
        weights = {"sensitivity": {tier: sens}, "audience": {audience: aud},
                   "reachability": {path: reach}, "modifiers": {}}
        score = sens * aud * reach
        for m in modifiers:
            score *= w["modifiers"][m]
            weights["modifiers"][m] = w["modifiers"][m]
        return round(score, 2), weights

    def _severity(self, score, rule):
        if rule.get("force_severity"):
            return rule["force_severity"]
        if score >= self.rs.severity["high"]:
            return "high"
        if score >= self.rs.severity["medium"]:
            return "medium"
        return "low"

    def _site_modifiers(self, site, as_of):
        mods = []
        age = _days(site.last_activity, as_of)
        if age is None or age > self.rs.limits["stale_site_days"]:
            mods.append("stale_site")
        if not site.owners:
            mods.append("ownerless_site")
        return mods

    def _finding(self, rule, site, target_id, tier, audience, path, modifiers, evidence, reachable):
        score, weights = self._score(tier, audience, path, modifiers)
        return Finding(id=finding_id(rule["id"], target_id), rule_id=rule["id"], site_id=site.id,
                       target_id=target_id, title=rule["title"], score=score,
                       severity=self._severity(score, rule), sensitivity=tier, audience=audience,
                       reachability=path, weights=weights, modifiers=tuple(modifiers),
                       evidence=tuple(evidence), reachable_users=reachable)

    # ------------------------------------------------------------ main
    def assess(self, snap: Snapshot, labels: LabelSet) -> Assessment:
        res = Assessment(snapshot=snap, ruleset=self.rs, labels=labels)
        r = Reach(snap)
        lim = self.rs.limits
        rules = {x["check"]: x for x in self.rs.rules}
        assessed = {s.id: s for s in snap.sites if s.assessment_status == "assessed"}
        for item in snap.items:
            if item.site_id in assessed:
                lab, hints = labels.resolve(item, assessed[item.site_id])
                res.effective_labels[item.id] = lab
                res.sit[item.id] = hints
        out = []

        def guest_mod(markers):
            return ["guest_present"] if any(r.is_guest(m) for m in markers) else []

        def tier_ok(tier, rule):
            return tier_rank(tier) >= tier_rank(rule["min_tier"])

        for site in assessed.values():
            site_mods = self._site_modifiers(site, snap.as_of)
            site_items = [i for i in snap.items if i.site_id == site.id]
            intended = r.intended(site.id)
            site_acc = r.site_access(site.id)
            site_markers = r.markers(site_acc)

            # R001 at site level: EEEU granted on the whole site
            rule = rules.get("eeeu_on_sensitive")
            if rule and any(a.principal_id == "eeeu" for a in site_acc):
                sens = [i for i in site_items if not i.unique_permissions
                        and tier_ok(res.effective_labels[i.id].tier, rule)]
                if sens:
                    top = max((res.effective_labels[i.id].tier for i in sens), key=tier_rank)
                    out.append(self._finding(rule, site, site.id, top, "all_internal", "inherited_grant",
                                             guest_mod(site_markers) + site_mods,
                                             [f"site grant to Everyone except external users",
                                              f"{len(sens)} items at {rule['min_tier']} or above inherit it"],
                                             len(r.internal)))

            # R007 site hygiene
            rule = rules.get("ownerless_or_inactive_site")
            if rule and ("ownerless_site" in site_mods or "stale_site" in site_mods):
                tiers = [res.effective_labels[i.id].tier for i in site_items] or ["public"]
                top = max(tiers, key=tier_rank)
                ev = []
                if "ownerless_site" in site_mods:
                    ev.append("no site owner recorded")
                if "stale_site" in site_mods:
                    ev.append(f"last activity {site.last_activity or 'unknown'}"
                              f" (> {lim['stale_site_days']} days before {snap.as_of})")
                out.append(self._finding(rule, site, site.id, top, r.audience(site_acc), "site_membership",
                                         guest_mod(site_markers) + site_mods, ev,
                                         len(r.users(site_markers))))

            # R008 when the whole label import failed: one finding per site
            rule = rules.get("unknown_sensitivity")
            if rule and labels.status != "fresh":
                out.append(self._finding(rule, site, site.id, UNKNOWN, r.audience(site_acc), "site_membership",
                                         site_mods, [f"label import {labels.status}: {labels.detail}",
                                                     "every item resolves to unknown = high"],
                                         len(r.users(site_markers))))

            for item in site_items:
                lab: Label = res.effective_labels[item.id]
                tier = lab.tier
                acc = r.item_access(item.id)
                markers = r.markers(acc)
                imods = guest_mod(markers) + (["broken_inheritance"] if item.unique_permissions else []) + site_mods
                lab_ev = f"label: {lab.display_name} [{lab.source}]"

                rule = rules.get("eeeu_on_sensitive")
                if rule and tier_ok(tier, rule):
                    direct = [a for a in acc if a.principal_id == "eeeu" and a.path == "direct_grant"]
                    if direct:
                        out.append(self._finding(rule, site, item.id, tier, "all_internal", "direct_grant", imods,
                                                 [direct[0].via, lab_ev, item.path], len(r.internal)))

                for check, scope in (("org_link", "organization-wide link"), ("anonymous_link", "anonymous link")):
                    rule = rules.get(check)
                    if not rule or not tier_ok(tier, rule) or tier == "public":
                        continue
                    hits = [a for a in acc if a.path == "sharing_link" and a.via.startswith(scope)]
                    if hits:
                        aud = "anonymous" if check == "anonymous_link" else "all_internal"
                        out.append(self._finding(rule, site, item.id, tier, aud, "sharing_link", imods,
                                                 [hits[0].via, lab_ev, item.path], len(r.internal)))

                rule = rules.get("broken_inheritance_outside_audience")
                if rule and item.unique_permissions and tier_ok(tier, rule):
                    direct = [a for a in acc if a.path == "direct_grant"]
                    dm = r.markers(direct)
                    outside = r.users(dm) - intended
                    if outside or ALL_INTERNAL in dm or ANYONE in dm:
                        who = sorted({a.principal_id for a in direct
                                      if r.users(r.expand(a.principal_id)) - intended})
                        out.append(self._finding(rule, site, item.id, tier, r.audience(direct), "direct_grant",
                                                 imods, [f"unique permissions; outside the site audience: "
                                                         f"{', '.join(who)}",
                                                         f"people outside the intended audience: {len(outside)}",
                                                         lab_ev, item.path], len(outside)))

                rule = rules.get("stale_guest")
                if rule and tier_ok(tier, rule):
                    for a in acc:
                        for g in sorted(x for x in r.expand(a.principal_id) if r.is_guest(x)):
                            age = _days(r.p[g].last_sign_in, snap.as_of)
                            if age is None or age > lim["stale_guest_days"]:
                                target = item.id if a.path != "inherited_grant" else site.id
                                out.append(self._finding(rule, site, target, tier, "external_guest", a.path, imods,
                                                         [f"guest {g} last sign-in {r.p[g].last_sign_in} "
                                                          f"({age} days)", a.via, lab_ev], 1))

                rule = rules.get("sit_without_label")
                hints = res.sit.get(item.id, ())
                if rule and hints:
                    explicit = labels.explicit(item)
                    if explicit is None or explicit.rank < tier_rank(rule["min_tier"]):
                        out.append(self._finding(rule, site, item.id, "confidential", r.audience(acc),
                                                 acc[0].path if acc else "inherited_grant", imods,
                                                 list(hints) + [f"explicit label: "
                                                                f"{explicit.display_name if explicit else 'none'}",
                                                                item.path], len(r.users(markers))))

                rule = rules.get("unknown_sensitivity")
                if rule and labels.status == "fresh" and lab.is_unknown:
                    out.append(self._finding(rule, site, item.id, UNKNOWN, r.audience(acc),
                                             acc[0].path if acc else "inherited_grant", imods,
                                             ["no item label, no site default label, no SIT hint", item.path],
                                             len(r.users(markers))))

        # de-duplicate (a site-level target can be hit from several items)
        uniq = {}
        for f in out:
            if f.id not in uniq or f.score > uniq[f.id].score:
                uniq[f.id] = f
        findings = sorted(uniq.values(), key=lambda f: (-f.score, f.rule_id, f.target_id))
        for f in findings:
            exc = self._exception_for(f, snap.as_of)
            (res.suppressed if exc else res.findings).append(f)
        return res

    def _exception_for(self, f, as_of):
        for e in self.exceptions:
            if e["rule_id"] == f.rule_id and e["target_id"] == f.target_id and e["expires"] >= as_of:
                if not e.get("owner") or not e.get("reason"):
                    continue    # an exception needs a named owner and a reason
                return e
        return None
