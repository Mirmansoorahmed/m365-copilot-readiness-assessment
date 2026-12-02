"""Label resolution with a fail-closed default.

Order for one item: explicit item label -> site default label -> SIT-inferred
"confidential" -> unknown. If the label import is missing or older than the
allowed age, every item resolves to ``unknown`` (treated as high, no-go).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from m365cra.classify.sit import sit_hints
from m365cra.model import UNKNOWN_LABEL, Item, Label, Site


@dataclass
class LabelSet:
    status: str                                  # fresh | stale | missing
    catalogue: dict = field(default_factory=dict)   # label id -> Label
    item_labels: dict = field(default_factory=dict)  # item id -> label id
    container_labels: dict = field(default_factory=dict)
    exported_at: str | None = None
    source: str = "import"
    detail: str = ""

    def resolve(self, item: Item, site: Site) -> tuple[Label, tuple[str, ...]]:
        """Return (effective label, SIT hints)."""
        hints = sit_hints(item.text_sample)
        if self.status != "fresh":
            return UNKNOWN_LABEL, hints
        lid = self.item_labels.get(item.id) or item.label_id
        if lid and lid in self.catalogue:
            return self.catalogue[lid], hints
        dlid = self.container_labels.get(site.id) or site.default_label_id
        if dlid and dlid in self.catalogue:
            base = self.catalogue[dlid]
            return Label(base.id, base.display_name + " (site default)", base.tier,
                         "container-default", base.tags), hints
        if hints:
            return Label("inferred-confidential", "Confidential (inferred from SIT)", "confidential",
                         "inferred"), hints
        return UNKNOWN_LABEL, hints

    def explicit(self, item: Item) -> Label | None:
        lid = self.item_labels.get(item.id) or item.label_id
        return self.catalogue.get(lid) if (lid and self.status == "fresh") else None


def _age_days(exported_at: str, as_of: str) -> int:
    exp = datetime.fromisoformat(exported_at.replace("Z", "+00:00")).date()
    return (date.fromisoformat(as_of) - exp).days


def load_purview_export(path: str | Path | None, as_of: str, max_age_days: int) -> LabelSet:
    if path is None or not Path(path).exists():
        return LabelSet(status="missing", detail=f"label export not found: {path}")
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    age = _age_days(raw["exported_at"], as_of)
    cat = {l["id"]: Label(l["id"], l["name"], l["tier"], "import") for l in raw["labels"]}
    ls = LabelSet(status="fresh", catalogue=cat,
                  item_labels={x["item_id"]: x["label_id"] for x in raw.get("item_labels", [])},
                  container_labels={x["site_id"]: x["label_id"] for x in raw.get("container_labels", [])},
                  exported_at=raw["exported_at"], detail=f"export age {age} days (limit {max_age_days})")
    if age > max_age_days or age < 0:
        ls.status = "stale"
    return ls
