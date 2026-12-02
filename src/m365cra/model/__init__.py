"""Vendor-neutral canonical model.

Adapters (synthetic fixtures, Microsoft Graph, later others) fill these
objects; the scoring core never sees a vendor type. All objects are frozen,
so the planner and the what-if engine can only build modified copies.
"""
from __future__ import annotations

from dataclasses import dataclass, field

TIERS = ("public", "internal", "confidential", "highly_confidential")
TIER_RANK = {"public": 1, "internal": 2, "confidential": 3, "highly_confidential": 4}
UNKNOWN = "unknown"
LABEL_SOURCES = ("import", "graph-extract", "container-default", "inferred", UNKNOWN)
PRINCIPAL_KINDS = ("user", "group", "guest", "eeeu", "anonymous")
LINK_SCOPES = ("anonymous", "organization", "users")
ASSESSMENT_STATUS = ("assessed", "partial", "not_assessed")

EEEU_ID = "eeeu"            # "Everyone except external users" (spo-grid-all-users)
ANYONE_ID = "anonymous"     # holder of an anonymous ("anyone") link


def tier_rank(tier: str) -> int:
    """Unknown sensitivity ranks as the highest tier: fail closed."""
    return 4 if tier == UNKNOWN else TIER_RANK[tier]


@dataclass(frozen=True)
class Label:
    id: str
    display_name: str
    tier: str                  # one of TIERS or "unknown"
    source: str = "import"     # one of LABEL_SOURCES
    tags: tuple[str, ...] = ()  # original classification tags, kept verbatim

    def __post_init__(self):
        if self.tier != UNKNOWN and self.tier not in TIER_RANK:
            raise ValueError(f"unknown tier {self.tier!r}")
        if self.source not in LABEL_SOURCES:
            raise ValueError(f"unknown label source {self.source!r}")
        if self.source == UNKNOWN and self.tier != UNKNOWN:
            raise ValueError("a label with source 'unknown' must have tier 'unknown'")

    @property
    def rank(self) -> int:
        return tier_rank(self.tier)

    @property
    def is_unknown(self) -> bool:
        return self.tier == UNKNOWN


UNKNOWN_LABEL = Label(id=UNKNOWN, display_name="Unknown (treated as high)", tier=UNKNOWN, source=UNKNOWN)


@dataclass(frozen=True)
class Principal:
    id: str
    kind: str
    display_name: str = ""
    department: str | None = None
    members: tuple[str, ...] = ()        # groups only: user, guest or nested group ids
    last_sign_in: str | None = None      # ISO date; guests use it for staleness

    def __post_init__(self):
        if self.kind not in PRINCIPAL_KINDS:
            raise ValueError(f"unknown principal kind {self.kind!r}")


@dataclass(frozen=True)
class Owner:
    principal_id: str
    role: str = "owner"


@dataclass(frozen=True)
class Site:
    id: str
    name: str
    department: str
    owners: tuple[Owner, ...] = ()
    member_groups: tuple[str, ...] = ()   # intended audience of the site
    last_activity: str | None = None
    default_label_id: str | None = None
    wave: int = 1
    assessment_status: str = "assessed"

    def __post_init__(self):
        if self.assessment_status not in ASSESSMENT_STATUS:
            raise ValueError(f"unknown assessment status {self.assessment_status!r}")


@dataclass(frozen=True)
class Item:
    id: str
    site_id: str
    path: str
    label_id: str | None = None
    unique_permissions: bool = False     # broken inheritance
    text_sample: str | None = None       # synthetic fixtures only; live content is not read


@dataclass(frozen=True)
class Grant:
    principal_id: str
    target_id: str                        # site id or item id
    role: str = "read"
    inherited_from: str | None = None     # absent on a unique (direct) permission

    @property
    def source(self) -> str:
        return "inherited" if self.inherited_from else "direct"


@dataclass(frozen=True)
class Link:
    id: str
    target_id: str
    scope: str
    recipients: tuple[str, ...] = ()

    def __post_init__(self):
        if self.scope not in LINK_SCOPES:
            raise ValueError(f"unknown link scope {self.scope!r}")


@dataclass(frozen=True)
class Finding:
    id: str
    rule_id: str
    site_id: str
    target_id: str
    title: str
    score: float
    severity: str
    sensitivity: str
    audience: str
    reachability: str
    weights: dict = field(default_factory=dict, compare=False, hash=False)
    modifiers: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    reachable_users: int = 0


@dataclass(frozen=True)
class Snapshot:
    """Everything one collector run produced, plus scan-level flags."""
    tenant: str
    as_of: str
    sites: tuple[Site, ...]
    items: tuple[Item, ...]
    principals: tuple[Principal, ...]
    grants: tuple[Grant, ...]
    links: tuple[Link, ...]
    labels: dict = field(default_factory=dict, compare=False, hash=False)  # item/site id -> Label
    partial_scan: bool = False
    label_status: str = "fresh"            # fresh | stale | missing
    notes: tuple[str, ...] = ()

    def site(self, site_id: str) -> Site:
        return next(s for s in self.sites if s.id == site_id)

    def principal(self, pid: str) -> Principal | None:
        return next((p for p in self.principals if p.id == pid), None)
