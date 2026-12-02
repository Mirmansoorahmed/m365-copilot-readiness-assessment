"""Collector run with a per-site checkpoint, resume and a partial-scan flag.

The run is a single point of failure, so it is made restartable: after each
site the collected data is written to the checkpoint file. A restart with the
same checkpoint skips finished sites. Sites that stay throttled are marked
``partial``; sites without a Sites.Selected grant are ``not_assessed``.
Neither can ever become a go.
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

from m365cra.collector.errors import GrantMissing, Throttled
from m365cra.model import Grant, Item, Link, Snapshot


def _dump(objs):
    return [dataclasses.asdict(o) for o in objs]


class Collector:
    def __init__(self, adapter, checkpoint: str | Path | None = None, audit=None):
        self.adapter = adapter
        self.checkpoint = Path(checkpoint) if checkpoint else None
        self.audit = audit
        self.read: list = []         # sites read in this run
        self.resumed: list = []      # sites taken from the checkpoint

    def _log(self, kind, **data):
        if self.audit is not None:
            self.audit.append(kind, **data)

    def _load(self) -> dict:
        if self.checkpoint and self.checkpoint.exists():
            return json.loads(self.checkpoint.read_text(encoding="utf-8"))
        return {"sites": {}}

    def _save(self, state):
        if self.checkpoint:
            self.checkpoint.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.checkpoint.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
            tmp.replace(self.checkpoint)

    def run(self) -> Snapshot:
        info = self.adapter.tenant_info()
        state = self._load()
        sites = list(self.adapter.list_containers())
        resumed = [s for s in state["sites"] if state["sites"][s]["status"] != "partial"]
        if resumed:
            self._log("resume", sites_from_checkpoint=sorted(resumed))
        for site in sites:
            prev = state["sites"].get(site.id)
            if prev and prev["status"] in ("assessed", "not_assessed"):
                self.resumed.append(site.id)
                continue
            self.read.append(site.id)
            try:
                items = list(self.adapter.list_items(site.id))
                grants = list(self.adapter.list_grants(site.id))
                links = list(self.adapter.list_links(site.id))
                state["sites"][site.id] = {"status": "assessed", "items": _dump(items),
                                           "grants": _dump(grants), "links": _dump(links)}
                self._log("collect", site=site.id, items=len(items), grants=len(grants), links=len(links))
            except GrantMissing as exc:
                state["sites"][site.id] = {"status": "not_assessed", "reason": str(exc)}
                self._log("collect_skipped", site=site.id, status="not_assessed", reason=str(exc))
            except Throttled as exc:
                state["sites"][site.id] = {"status": "partial", "reason": str(exc)}
                self._log("collect_failed", site=site.id, status="partial", reason=str(exc))
            self._save(state)

        out_sites, items, grants, links, notes = [], [], [], [], []
        for site in sites:
            st = state["sites"][site.id]
            out_sites.append(dataclasses.replace(site, assessment_status=st["status"]))
            if st["status"] == "assessed":
                items += [Item(**i) for i in st["items"]]
                grants += [Grant(**g) for g in st["grants"]]
                links += [Link(**{**l, "recipients": tuple(l["recipients"])}) for l in st["links"]]
            else:
                notes.append(f"{site.name}: {st['status']} ({st.get('reason', '')})")
        principals = tuple(self.adapter.list_principals())
        return Snapshot(tenant=info["tenant"], as_of=info["as_of"], sites=tuple(out_sites),
                        items=tuple(items), principals=principals, grants=tuple(grants),
                        links=tuple(links),
                        partial_scan=any(s.assessment_status == "partial" for s in out_sites),
                        notes=tuple(notes))
