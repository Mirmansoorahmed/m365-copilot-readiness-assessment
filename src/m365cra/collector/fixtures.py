"""Default, offline SourceAdapter over the seeded synthetic tenant."""
from __future__ import annotations

import json
from pathlib import Path

from m365cra.collector.errors import GrantMissing, Throttled
from m365cra.fixtures.generator import DEFAULT_SEED, generate
from m365cra.model import Grant, Item, Link, Owner, Principal, Site

REPO_FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "northwind"


def default_fixture_dir(fallback_dir: str | Path) -> Path:
    """The committed fixtures when running from the repo; otherwise generate the same
    files (byte-identical, same seed) into ``fallback_dir``. Without this a normal
    ``pip install`` found no label export and every site failed closed."""
    if (REPO_FIXTURES / "tenant.json").exists():
        return REPO_FIXTURES
    from m365cra.fixtures.generator import write
    write(fallback_dir, DEFAULT_SEED)
    return Path(fallback_dir)


def load_tenant(path: str | Path | None = None, seed: int | None = None) -> dict:
    if seed is not None:
        return generate(seed)["tenant.json"]
    p = Path(path) if path else REPO_FIXTURES
    if (p / "tenant.json").exists():
        return json.loads((p / "tenant.json").read_text(encoding="utf-8"))
    return generate(DEFAULT_SEED)["tenant.json"]


class FixtureAdapter:
    """Reads the synthetic tenant. Behaves like a read-only, Sites.Selected source:

    * a site without ``selected_grant`` raises ``GrantMissing`` (customer admin never granted it);
    * ``throttle_sites`` simulates a source that keeps answering 429 for those sites;
    * ``interrupt_after`` raises ``KeyboardInterrupt`` after N sites, to test checkpoint/resume.
    """

    name = "fixtures"

    def __init__(self, path=None, seed=None, throttle_sites=(), interrupt_after=None):
        self._t = load_tenant(path, seed)
        self.throttle_sites = set(throttle_sites)
        self.interrupt_after = interrupt_after
        self._served = 0
        self.calls: list[tuple[str, str]] = []

    def tenant_info(self) -> dict:
        return {"tenant": self._t["tenant"], "as_of": self._t["as_of"]}

    def _site_raw(self, cid):
        return next(s for s in self._t["sites"] if s["id"] == cid)

    def _gate(self, cid):
        self.calls.append(("GET", cid))
        if not self._site_raw(cid).get("selected_grant", True):
            raise GrantMissing(f"no Sites.Selected read grant for {cid}")
        if cid in self.throttle_sites:
            raise Throttled(f"{cid}: still throttled after retry budget")

    def list_containers(self):
        for s in self._t["sites"]:
            yield Site(id=s["id"], name=s["name"], department=s["department"],
                       owners=tuple(Owner(o) for o in s["owners"]),
                       member_groups=tuple(s["member_groups"]), last_activity=s["last_activity"],
                       default_label_id=s["default_label_id"], wave=s["wave"])

    def list_items(self, container_id):
        self._gate(container_id)
        if self.interrupt_after is not None:
            if self._served >= self.interrupt_after:
                raise KeyboardInterrupt(f"simulated interrupt before {container_id}")
            self._served += 1
        return [Item(id=i["id"], site_id=i["site_id"], path=i["path"], label_id=i["label_id"],
                     unique_permissions=i["unique_permissions"], text_sample=i["text_sample"])
                for i in self._t["items"] if i["site_id"] == container_id]

    def _item_ids(self, cid):
        return {i["id"] for i in self._t["items"] if i["site_id"] == cid}

    def list_grants(self, container_id):
        self._gate(container_id)
        ids = self._item_ids(container_id) | {container_id}
        return [Grant(principal_id=g["principal_id"], target_id=g["target_id"], role=g["role"],
                      inherited_from=g["inherited_from"])
                for g in self._t["grants"] if g["target_id"] in ids]

    def list_links(self, container_id):
        self._gate(container_id)
        ids = self._item_ids(container_id)
        return [Link(id=l["id"], target_id=l["target_id"], scope=l["scope"],
                     recipients=tuple(l.get("recipients", ())))
                for l in self._t["links"] if l["target_id"] in ids]

    def list_principals(self):
        return [Principal(id=p["id"], kind=p["kind"], display_name=p.get("display_name", ""),
                          department=p.get("department"), members=tuple(p.get("members", ())),
                          last_sign_in=p.get("last_sign_in"))
                for p in self._t["principals"]]

    def get_label(self, item_id):
        return None  # labels come from the import (label export / DG pack) by default
