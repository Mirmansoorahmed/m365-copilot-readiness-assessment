"""Thin, optional, file-based import of a ``label-pack.json`` from the
enterprise-data-governance-quality-platform.

The pack keeps its own classification tags; this adapter only maps tag
prefixes to the four canonical sensitivity tiers and stores the tags verbatim
on the Label. It defines no label names of its own (no second taxonomy). A tag
set with no mapped prefix resolves to ``unknown`` (treated as high).

Pack shape (one row per asset): asset_id, field, classification[], owner,
steward, fit_for_ai, policy_version; top level: pack_version, generated_at.
For Microsoft 365, ``asset_id`` is a site id (container default) or an item id.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from m365cra.classify.labels import LabelSet
from m365cra.model import TIER_RANK, UNKNOWN, Label

# tag prefix -> canonical tier (highest match wins)
PREFIX_TIER = {"pii.": "highly_confidential", "confidential.": "confidential", "master.": "internal",
               "public": "public"}
REQUIRED = ("asset_id", "classification", "owner", "policy_version")


def tier_for(tags) -> str:
    best = None
    for t in tags:
        for prefix, tier in PREFIX_TIER.items():
            if t == prefix or t.startswith(prefix):
                if best is None or TIER_RANK[tier] > TIER_RANK[best]:
                    best = tier
    return best or UNKNOWN


def to_label(tags) -> Label:
    tags = tuple(tags)
    tier = tier_for(tags)
    lid = "dg:" + "+".join(tags)
    if tier == UNKNOWN:
        return Label(lid, ", ".join(tags), UNKNOWN, UNKNOWN, tags)
    return Label(lid, ", ".join(tags), tier, "import", tags)


def load_label_pack(path, as_of: str, max_age_days: int) -> LabelSet:
    p = Path(path)
    if not p.exists():
        return LabelSet(status="missing", source="dg-label-pack", detail=f"label pack not found: {p}")
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        rows = raw["labels"]
        generated = datetime.fromisoformat(raw["generated_at"].replace("Z", "+00:00")).date()
        for r in rows:
            missing = [k for k in REQUIRED if k not in r]
            if missing:
                raise KeyError(f"row {r.get('asset_id')} lacks {missing}")
    except (KeyError, ValueError, TypeError) as exc:
        return LabelSet(status="missing", source="dg-label-pack", detail=f"label pack unreadable: {exc}")
    age = (date.fromisoformat(as_of) - generated).days
    cat, items, containers = {}, {}, {}
    for r in rows:
        lab = to_label(r["classification"])
        if lab.is_unknown:
            continue          # unmapped tags: leave the asset unresolved -> unknown (fail closed)
        cat[lab.id] = lab
        target = containers if str(r["asset_id"]).startswith("site-") or r.get("field") == "site" else items
        target[r["asset_id"]] = lab.id
    ls = LabelSet(status="fresh", catalogue=cat, item_labels=items, container_labels=containers,
                  exported_at=raw["generated_at"], source="dg-label-pack",
                  detail=f"pack {raw.get('pack_version', '?')}, age {age} days (limit {max_age_days})")
    if age > max_age_days or age < 0:
        ls.status = "stale"
    return ls
