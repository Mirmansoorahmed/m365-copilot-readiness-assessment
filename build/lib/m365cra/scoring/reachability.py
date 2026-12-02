"""Who can really reach an item: nested groups, EEEU, links, inheritance."""
from __future__ import annotations

from dataclasses import dataclass

from m365cra.model import ANYONE_ID, Snapshot

ALL_INTERNAL = "*internal"
ANYONE = "*anyone"


@dataclass(frozen=True)
class Access:
    principal_id: str
    path: str          # inherited_grant | direct_grant | sharing_link
    via: str           # human-readable evidence


class Reach:
    def __init__(self, snap: Snapshot):
        self.snap = snap
        self.p = {p.id: p for p in snap.principals}
        self.internal = frozenset(p.id for p in snap.principals if p.kind == "user")
        self.items = {i.id: i for i in snap.items}
        self.sites = {s.id: s for s in snap.sites}
        self._site_grants, self._item_grants, self._links = {}, {}, {}
        for g in snap.grants:
            bucket = self._site_grants if g.target_id in self.sites else self._item_grants
            bucket.setdefault(g.target_id, []).append(g)
        for l in snap.links:
            self._links.setdefault(l.target_id, []).append(l)
        self._cache = {}

    # -- principals
    def expand(self, pid: str, _seen=None) -> frozenset:
        """Principal -> set of user/guest ids, or the markers ALL_INTERNAL / ANYONE."""
        if pid in self._cache:
            return self._cache[pid]
        seen = set(_seen or ())
        if pid in seen:            # nested-group cycle
            return frozenset()
        seen.add(pid)
        p = self.p.get(pid)
        if pid == ANYONE_ID:
            out = frozenset({ANYONE})
        elif p is None:
            out = frozenset({pid})
        elif p.kind == "eeeu":
            out = frozenset({ALL_INTERNAL})
        elif p.kind == "group":
            acc = set()
            for m in p.members:
                acc |= self.expand(m, seen)
            out = frozenset(acc)
        else:
            out = frozenset({pid})
        self._cache[pid] = out
        return out

    def users(self, markers) -> frozenset:
        """Resolve markers to concrete identities (internal users + guests)."""
        acc = set()
        for m in markers:
            if m in (ALL_INTERNAL, ANYONE):
                acc |= self.internal
            else:
                acc.add(m)
        return frozenset(acc)

    def is_guest(self, pid) -> bool:
        p = self.p.get(pid)
        return p is not None and p.kind == "guest"

    # -- items and sites
    def site_access(self, site_id) -> list[Access]:
        return [Access(g.principal_id, "inherited_grant", f"site grant to {g.principal_id} ({g.role})")
                for g in self._site_grants.get(site_id, [])]

    def item_access(self, item_id) -> list[Access]:
        item = self.items[item_id]
        out = [] if item.unique_permissions else self.site_access(item.site_id)
        out += [Access(g.principal_id, "direct_grant", f"unique permission for {g.principal_id} ({g.role})")
                for g in self._item_grants.get(item_id, [])]
        for l in self._links.get(item_id, []):
            if l.scope == "anonymous":
                out.append(Access(ANYONE_ID, "sharing_link", f"anonymous link {l.id}"))
            elif l.scope == "organization":
                out.append(Access("eeeu", "sharing_link", f"organization-wide link {l.id}"))
            else:
                out += [Access(r, "sharing_link", f"link {l.id} for named people") for r in l.recipients]
        return out

    def markers(self, accesses) -> frozenset:
        acc = set()
        for a in accesses:
            acc |= self.expand(a.principal_id)
        return frozenset(acc)

    def audience(self, accesses) -> str:
        m = self.markers(accesses)
        if ANYONE in m:
            return "anonymous"
        if ALL_INTERNAL in m:
            return "all_internal"
        if any(self.is_guest(x) for x in m):
            return "external_guest"
        if any(self.p.get(a.principal_id) and self.p[a.principal_id].kind == "group" for a in accesses):
            return "department_group"
        return "named_users"

    def intended(self, site_id) -> frozenset:
        """The site's intended audience: expanded member groups plus owners."""
        s = self.sites[site_id]
        acc = set(o.principal_id for o in s.owners)
        for g in s.member_groups:
            acc |= self.expand(g)
        return frozenset(acc)
