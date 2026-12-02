"""Optional, read-only Microsoft Graph adapter (install with the ``graph`` extra).

* Certificate credential only; a client secret is refused.
* ``Sites.Selected``: the customer admin grants ``read`` per site. The tool
  never grants itself anything. A site without the grant answers 403 and is
  marked not assessed.
* Every request passes the read-only guard first (GET/HEAD, ``$batch`` of
  GETs, ``extractSensitivityLabels`` only in graph-extract mode).
* Throttling: honours ``Retry-After``, otherwise exponential backoff with
  jitter; after the retry budget the site becomes ``partial``.
* Permissions are read in ``$batch`` requests of at most 20 GETs; items are
  read with delta queries, so a re-scan only fetches changes.

The heavy dependencies (msal, requests) are imported lazily, so importing this
module never needs them and the fixture path works without the extra.
"""
from __future__ import annotations

import importlib.util
import random
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import yaml

from m365cra.classify.labels import LabelSet
from m365cra.collector.errors import AdapterUnavailable, CollectorError, GrantMissing, Throttled
from m365cra.http.guard import MAX_BATCH, ReadOnlyGuard
from m365cra.model import UNKNOWN, Grant, Item, Label, Link, Owner, Principal, Site

GRAPH = "https://graph.microsoft.com/v1.0"
EEEU_CLAIM = "spo-grid-all-users"
RETRY_STATUS = {429, 503, 504}


@dataclass
class GraphConfig:
    tenant_id: str
    client_id: str
    certificate_path: str
    certificate_thumbprint: str
    site_ids: list
    tenant_name: str = "tenant"
    internal_domains: list = field(default_factory=list)
    member_groups: dict = field(default_factory=dict)   # site id -> [group ids]: the intended audience
    waves: dict = field(default_factory=dict)            # site id -> wave number
    label_tiers: dict = field(default_factory=dict)      # sensitivity label id -> tier (graph-extract)
    expand_groups: bool = False                         # needs GroupMember.Read.All (read-only), opt-in
    max_retries: int = 6
    backoff_base: float = 1.0

    @classmethod
    def from_dict(cls, raw: dict) -> "GraphConfig":
        if "client_secret" in raw:
            raise ValueError("client secrets are not accepted: use a certificate (certificate_path + thumbprint)")
        for key in ("tenant_id", "client_id", "certificate_path", "certificate_thumbprint", "site_ids"):
            if not raw.get(key):
                raise ValueError(f"graph config is missing '{key}'")
        return cls(**raw)

    @classmethod
    def from_yaml(cls, path) -> "GraphConfig":
        return cls.from_dict(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})


@dataclass
class Response:
    status: int
    headers: dict
    body: dict


def graph_extra_available() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in ("msal", "requests"))


def certificate_token_provider(cfg: GraphConfig):   # pragma: no cover - needs a real tenant
    import msal
    key = Path(cfg.certificate_path).read_text(encoding="utf-8")
    app = msal.ConfidentialClientApplication(
        cfg.client_id, authority=f"https://login.microsoftonline.com/{cfg.tenant_id}",
        client_credential={"private_key": key, "thumbprint": cfg.certificate_thumbprint})

    def token():
        res = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
        if "access_token" not in res:
            raise CollectorError(f"token request failed: {res.get('error')}")
        return res["access_token"]
    return token


def requests_transport():   # pragma: no cover - needs a real tenant
    import requests
    session = requests.Session()

    def send(method, url, headers, body):
        r = session.request(method, url, headers=headers, json=body, timeout=60)
        try:
            data = r.json()
        except ValueError:
            data = {}
        return Response(r.status_code, dict(r.headers), data)
    return send


def load_graph_adapter(config_path, graph_extract=False, **kw):
    if not graph_extra_available():
        raise AdapterUnavailable("the Graph adapter needs the optional extra: pip install 'm365cra[graph]'. "
                                 "Not falling back to fixtures.")
    cfg = GraphConfig.from_yaml(config_path)
    return GraphAdapter(cfg, transport=requests_transport(), token_provider=certificate_token_provider(cfg),
                        graph_extract=graph_extract, **kw)


class GraphAdapter:
    name = "graph"

    def __init__(self, cfg: GraphConfig, transport, token_provider, graph_extract=False,
                 sleep=time.sleep, rng=None, audit=None, today=None, state=None):
        self.cfg = cfg
        self.transport = transport
        self.token = token_provider
        self.guard = ReadOnlyGuard(graph_extract=graph_extract)
        self.graph_extract = graph_extract
        self.sleep = sleep
        self.rng = rng or random.Random()
        self.audit = audit
        self.today = today or date.today().isoformat()
        self.state = state or {"delta": {}, "items": {}}
        self._perms: dict = {}          # site -> {"root": [...], item id -> [...]}
        self._principals: dict = {}
        self._drive: dict = {}
        self.requests: list = []        # (method, path) for inspection

    # ---------------------------------------------------------------- http
    def _send(self, method, url, body=None):
        url = url if url.startswith("http") else GRAPH + url
        self.guard.check(method, url, body)
        for attempt in range(self.cfg.max_retries + 1):
            self.requests.append((method, urlparse(url).path))
            resp = self.transport(method, url, {"Authorization": f"Bearer {self.token()}"}, body)
            if self.audit is not None:
                self.audit.append("api_call", method=method, path=urlparse(url).path, status=resp.status)
            if resp.status not in RETRY_STATUS:
                return resp
            if attempt == self.cfg.max_retries:
                break
            self.sleep(self._delay(resp.headers, attempt))
        raise Throttled(f"{method} {urlparse(url).path}: still throttled after {self.cfg.max_retries} retries")

    def _delay(self, headers, attempt):
        backoff = self.cfg.backoff_base * (2 ** attempt)
        retry_after = headers.get("Retry-After") or headers.get("retry-after")
        base = max(float(retry_after), backoff) if retry_after else backoff
        return base + self.rng.uniform(0, base * 0.1)

    def _get(self, url, site_id=None):
        resp = self._send("GET", url)
        if resp.status in (401, 403, 404) and site_id:
            raise GrantMissing(f"{site_id}: HTTP {resp.status} (no Sites.Selected read grant?)")
        if resp.status >= 400:
            raise CollectorError(f"GET {url}: HTTP {resp.status}")
        return resp.body

    def _paged(self, url, site_id=None):
        out, last = [], {}
        while url:
            last = self._get(url, site_id)
            out += last.get("value", [])
            url = last.get("@odata.nextLink")
        return out, last

    def _batch(self, sub_urls):
        """GET many URLs through $batch (<= 20 per request); retries throttled sub-requests."""
        results, pending = {}, list(sub_urls)
        attempt = 0
        while pending:
            next_round = []
            for i in range(0, len(pending), MAX_BATCH):
                chunk = pending[i:i + MAX_BATCH]
                body = {"requests": [{"id": str(n), "method": "GET", "url": u} for n, u in enumerate(chunk)]}
                resp = self._send("POST", "/$batch", body)
                if resp.status >= 400:
                    raise CollectorError(f"$batch failed: HTTP {resp.status}")
                wait = 0.0
                for r in resp.body.get("responses", []):
                    u = chunk[int(r["id"])]
                    if r["status"] in RETRY_STATUS:
                        next_round.append(u)
                        wait = max(wait, self._delay(r.get("headers", {}), attempt))
                    elif r["status"] >= 400:
                        results[u] = None
                    else:
                        results[u] = r.get("body", {}).get("value", [])
                if next_round and wait:
                    self.sleep(wait)
            if next_round:
                attempt += 1
                if attempt > self.cfg.max_retries:
                    raise Throttled(f"$batch: {len(next_round)} sub-requests still throttled")
            pending = next_round
        return results

    # ---------------------------------------------------------------- adapter API
    def tenant_info(self):
        return {"tenant": self.cfg.tenant_name, "as_of": self.today}

    def list_containers(self):
        for sid in self.cfg.site_ids:
            name, owners, activity = sid, (), None
            try:
                site = self._get(f"/sites/{sid}?$select=id,displayName,lastModifiedDateTime", sid)
                drive = self._get(f"/sites/{sid}/drive?$select=id,owner", sid)
                self._drive[sid] = drive.get("id")
                name = site.get("displayName", sid)
                activity = (site.get("lastModifiedDateTime") or "")[:10] or None
                owner = (drive.get("owner") or {})
                oid = (owner.get("user") or owner.get("group") or {}).get("id")
                owners = (Owner(oid),) if oid else ()
            except GrantMissing:
                pass
            yield Site(id=sid, name=name, department=name, owners=owners,
                       member_groups=tuple(self.cfg.member_groups.get(sid, ())), last_activity=activity,
                       wave=int(self.cfg.waves.get(sid, 1)))

    def _load_site(self, sid):
        if sid in self._perms:
            return
        known = self.state["items"].setdefault(sid, {})
        url = self.state["delta"].get(sid) or f"/sites/{sid}/drive/root/delta"
        values, last = self._paged(url, sid)
        for v in values:
            if "deleted" in v:
                known.pop(v["id"], None)
            elif "file" in v:
                parent = (v.get("parentReference") or {}).get("path", "").split("root:")[-1]
                known[v["id"]] = {"id": v["id"], "path": f"{parent}/{v.get('name', '')}"}
        if last.get("@odata.deltaLink"):
            self.state["delta"][sid] = last["@odata.deltaLink"]
        root, _ = self._paged(f"/sites/{sid}/drive/root/permissions", sid)
        urls = {iid: f"/sites/{sid}/drive/items/{iid}/permissions" for iid in sorted(known)}
        res = self._batch(list(urls.values())) if urls else {}
        self._perms[sid] = {"root": root, **{iid: res.get(u) or [] for iid, u in urls.items()}}

    def _principal_from(self, p):
        g = p.get("grantedToV2") or p.get("grantedTo") or {}
        if "siteUser" in g and EEEU_CLAIM in (g["siteUser"].get("loginName") or ""):
            return "eeeu"
        if "user" in g:
            u = g["user"]
            email = (u.get("email") or "").lower()
            internal = any(email.endswith("@" + d) for d in self.cfg.internal_domains)
            kind = "user" if (internal or not email) else "guest"
            self._principals.setdefault(u["id"], Principal(u["id"], kind, u.get("displayName", "")))
            return u["id"]
        if "group" in g:
            grp = g["group"]
            self._principals.setdefault(grp["id"], Principal(grp["id"], "group", grp.get("displayName", "")))
            return grp["id"]
        if "siteGroup" in g:
            pid = f"spgroup:{g['siteGroup'].get('displayName', g['siteGroup'].get('id'))}"
            self._principals.setdefault(pid, Principal(pid, "group", pid))
            return pid
        return None

    @staticmethod
    def _is_unique(perms):
        """An item has broken inheritance when it carries any permission that is not inherited."""
        return any(not p.get("inheritedFrom") for p in perms)

    def list_items(self, container_id):
        self._load_site(container_id)
        perms = self._perms[container_id]
        return [Item(id=iid, site_id=container_id, path=v["path"],
                     unique_permissions=self._is_unique(perms.get(iid, [])))
                for iid, v in sorted(self.state["items"][container_id].items())]

    def list_grants(self, container_id):
        self._load_site(container_id)
        perms = self._perms[container_id]
        out = []
        for p in perms["root"]:
            if "link" in p:
                continue
            pid = self._principal_from(p)
            if pid:
                out.append(Grant(pid, container_id, (p.get("roles") or ["read"])[0], None))
        for iid, plist in perms.items():
            if iid == "root":
                continue
            for p in plist:
                if "link" in p or p.get("inheritedFrom"):
                    continue
                pid = self._principal_from(p)
                if pid:
                    out.append(Grant(pid, iid, (p.get("roles") or ["read"])[0], None))
        return out

    def list_links(self, container_id):
        self._load_site(container_id)
        out = []
        for iid, plist in self._perms[container_id].items():
            if iid == "root":
                continue
            for p in plist:
                link = p.get("link")
                if not link or p.get("inheritedFrom"):
                    continue
                scope = link.get("scope", "users")
                recips = tuple(x["user"]["id"] for x in p.get("grantedToIdentitiesV2", []) if "user" in x)
                out.append(Link(p["id"], iid, scope if scope in ("anonymous", "organization") else "users", recips))
        return out

    def list_principals(self):
        out = dict(self._principals)
        out.setdefault("eeeu", Principal("eeeu", "eeeu", "Everyone except external users"))
        if self.cfg.expand_groups:
            for gid, p in list(out.items()):
                if p.kind == "group" and not gid.startswith("spgroup:"):
                    members, _ = self._paged(f"/groups/{gid}/transitiveMembers/microsoft.graph.user"
                                             f"?$select=id,displayName,userType")
                    for m in members:
                        kind = "guest" if m.get("userType") == "Guest" else "user"
                        out.setdefault(m["id"], Principal(m["id"], kind, m.get("displayName", "")))
                    out[gid] = Principal(gid, "group", p.display_name, members=tuple(m["id"] for m in members))
        return sorted(out.values(), key=lambda p: p.id)

    def get_label(self, item_id):
        """Import mode (default): returns None and makes no call. graph-extract: opt-in, read-type POST."""
        if not self.graph_extract:
            return None
        sid = next(s for s, items in self.state["items"].items() if item_id in items)
        resp = self._send("POST", f"/drives/{self._drive.get(sid)}/items/{item_id}/extractSensitivityLabels")
        labels = (resp.body or {}).get("labels", [])
        if not labels:
            return None
        lid = labels[0].get("sensitivityLabelId")
        tier = self.cfg.label_tiers.get(lid)
        if tier is None:
            return Label(UNKNOWN, f"unmapped label {lid}", UNKNOWN, UNKNOWN)
        return Label(lid, lid, tier, "graph-extract")


def labels_from_adapter(adapter) -> LabelSet:
    """Label set built from graph-extract (opt-in). Any failure leaves the import 'missing'."""
    if not getattr(adapter, "graph_extract", False):
        return LabelSet(status="missing", detail="graph-extract was not enabled")
    try:
        cat, item_labels = {}, {}
        for sid, items in adapter.state["items"].items():
            for iid in items:
                lab = adapter.get_label(iid)
                if lab is not None and not lab.is_unknown:
                    cat[lab.id] = lab
                    item_labels[iid] = lab.id
        return LabelSet(status="fresh", catalogue=cat, item_labels=item_labels, source="graph-extract",
                        detail=f"{len(item_labels)} labels read with extractSensitivityLabels")
    except CollectorError as exc:
        return LabelSet(status="missing", detail=f"graph-extract failed: {exc}")
