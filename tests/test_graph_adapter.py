"""Graph adapter tests. Mocked transport only: no tenant, no network, no msal/requests needed."""
import json
import random
from urllib.parse import urlparse

import pytest

from conformance import check_adapter
from m365cra.cli import main
from m365cra.classify.labels import LabelSet
from m365cra.collector import graph as graph_mod
from m365cra.collector.errors import AdapterUnavailable, Throttled
from m365cra.collector.graph import GraphAdapter, GraphConfig, Response, labels_from_adapter
from m365cra.collector.run import Collector
from m365cra.http.guard import WriteBlocked
from m365cra.model import Label
from m365cra.scoring.engine import Engine
from m365cra.scoring.rules import load_ruleset

EEEU_LOGIN = "c:0-.f|rolemanager|spo-grid-all-users/00000000-0000-0000-0000-000000000000"
CFG = dict(tenant_id="t", client_id="c", certificate_path="/secure/cert.pem", certificate_thumbprint="AB12",
           site_ids=["site-a", "site-b"], tenant_name="Northwind Advisory (mock)",
           internal_domains=["northwind.example"], member_groups={"site-a": ["grp-a"]},
           label_tiers={"lbl-hc": "highly_confidential"})


def perm_user(pid, uid, email, inherited=False):
    p = {"id": pid, "roles": ["read"], "grantedToV2": {"user": {"id": uid, "email": email, "displayName": uid}}}
    if inherited:
        p["inheritedFrom"] = {"path": "/drive/root:"}
    return p


class FakeGraph:
    """Routes GETs to canned JSON; answers $batch; can throttle."""

    def __init__(self, n_items=3, throttle=None):
        self.calls = []
        self.queries = []
        self.throttle = dict(throttle or {})      # path -> number of 429s before success
        self.items = {f"i{n:02d}": {"id": f"i{n:02d}", "name": f"doc{n:02d}.docx", "file": {},
                                    "parentReference": {"path": "/drive/root:/Shared Documents"}}
                      for n in range(n_items)}
        self.item_perms = {iid: [perm_user("p-inh", "u-a1", "a1@northwind.example", inherited=True)]
                           for iid in self.items}
        self.item_perms["i01"] = [perm_user("p1", "u-guest", "someone@partner.example")]
        self.item_perms["i02"] = [{"id": "lnk", "roles": ["read"], "link": {"scope": "organization"}}]
        self.deleted = []

    def get(self, path, query):
        if path == "/v1.0/sites/site-b" or path.startswith("/v1.0/sites/site-b/"):
            return Response(403, {}, {"error": {"code": "accessDenied"}})
        if path == "/v1.0/sites/site-a":
            return Response(200, {}, {"id": "site-a", "displayName": "Site A", "lastModifiedDateTime": "2026-11-20T10:00:00Z"})
        if path == "/v1.0/sites/site-a/drive":
            return Response(200, {}, {"id": "drive-a", "owner": {"user": {"id": "u-owner"}}})
        if path == "/v1.0/sites/site-a/drive/root/delta":
            if "token=1" in query:
                return Response(200, {}, {"value": [{"id": d, "deleted": {}} for d in self.deleted],
                                          "@odata.deltaLink": "https://graph.microsoft.com/v1.0/sites/site-a/drive/root/delta?token=2"})
            return Response(200, {}, {"value": list(self.items.values()),
                                      "@odata.deltaLink": "https://graph.microsoft.com/v1.0/sites/site-a/drive/root/delta?token=1"})
        if path == "/v1.0/sites/site-a/drive/root/permissions":
            return Response(200, {}, {"value": [
                {"id": "r1", "roles": ["write"], "grantedToV2": {"group": {"id": "grp-a", "displayName": "A"}}},
                {"id": "r2", "roles": ["read"], "grantedToV2": {"siteUser": {"loginName": EEEU_LOGIN}}}]})
        if path.startswith("/v1.0/sites/site-a/drive/items/") and path.endswith("/permissions"):
            iid = path.split("/")[-2]
            return Response(200, {}, {"value": self.item_perms[iid]})
        return Response(404, {}, {})

    def __call__(self, method, url, headers, body):
        u = urlparse(url)
        self.calls.append((method, u.path, body))
        self.queries.append(u.query)
        assert headers["Authorization"] == "Bearer fake-token"
        if self.throttle.get(u.path):
            self.throttle[u.path] -= 1
            return Response(429, {"Retry-After": "3"}, {})
        if method == "GET":
            return self.get(u.path, u.query)
        if method == "POST" and u.path == "/v1.0/$batch":
            out = []
            for r in body["requests"]:
                res = self.get("/v1.0" + r["url"], "")
                out.append({"id": r["id"], "status": res.status, "body": res.body})
            return Response(200, {}, {"responses": out})
        if method == "POST" and u.path.endswith("/extractSensitivityLabels"):
            return Response(200, {}, {"labels": [{"sensitivityLabelId": "lbl-hc"}]})
        raise AssertionError(f"unexpected {method} {u.path}")


def adapter(fake=None, **kw):
    sleeps = []
    a = GraphAdapter(GraphConfig.from_dict(dict(CFG)), transport=fake or FakeGraph(), token_provider=lambda: "fake-token",
                     sleep=sleeps.append, rng=random.Random(1), today="2026-11-30", **kw)
    a.sleeps = sleeps
    return a


def test_conformance_with_mocked_transport():
    check_adapter(adapter())


def test_certificate_only_config():
    with pytest.raises(ValueError, match="client secrets"):
        GraphConfig.from_dict(dict(CFG, client_secret="s3cret"))
    with pytest.raises(ValueError, match="certificate_thumbprint"):
        GraphConfig.from_dict({k: v for k, v in CFG.items() if k != "certificate_thumbprint"})


def test_mapping_eeeu_guest_unique_and_links():
    a = adapter()
    items = {i.id: i for i in a.list_items("site-a")}
    assert not items["i00"].unique_permissions and items["i01"].unique_permissions
    grants = a.list_grants("site-a")
    assert any(g.principal_id == "eeeu" and g.target_id == "site-a" for g in grants)
    assert any(g.principal_id == "u-guest" and g.target_id == "i01" for g in grants)
    links = a.list_links("site-a")
    assert [(l.target_id, l.scope) for l in links] == [("i02", "organization")]
    kinds = {p.id: p.kind for p in a.list_principals()}
    assert kinds["u-guest"] == "guest" and kinds["eeeu"] == "eeeu" and kinds["grp-a"] == "group"


def test_missing_site_grant_becomes_not_assessed():
    snap = Collector(adapter()).run()
    status = {s.id: s.assessment_status for s in snap.sites}
    assert status == {"site-a": "assessed", "site-b": "not_assessed"}


def test_only_read_calls_leave_the_adapter():
    fake = FakeGraph(n_items=45)
    a = adapter(fake)
    Collector(a).run()
    for method, path, body in fake.calls:
        assert method == "GET" or (method == "POST" and path == "/v1.0/$batch")
        if body:
            assert len(body["requests"]) <= 20 and {r["method"] for r in body["requests"]} == {"GET"}
    batches = [c for c in fake.calls if c[1] == "/v1.0/$batch"]
    assert len(batches) == 3                                      # 45 permission reads -> 20 + 20 + 5


def test_throttle_honours_retry_after_with_backoff():
    fake = FakeGraph(throttle={"/v1.0/sites/site-a/drive/root/delta": 2})
    a = adapter(fake)
    a.list_items("site-a")
    assert len(a.sleeps) == 2 and all(s >= 3 for s in a.sleeps)   # Retry-After: 3 honoured
    assert a.sleeps[1] >= 3


def test_backoff_without_retry_after_grows():
    a = adapter()
    d = [a._delay({}, n) for n in range(4)]
    assert d[0] < d[1] < d[2] < d[3]
    assert all(1.0 * 2 ** n <= v <= 1.1 * 2 ** n for n, v in enumerate(d))   # jitter is bounded


def test_persistent_throttle_marks_site_partial_and_resume_finishes(tmp_path):
    cp = tmp_path / "cp.json"
    fake = FakeGraph(throttle={"/v1.0/sites/site-a/drive/root/delta": 99})
    snap = Collector(adapter(fake), checkpoint=cp).run()
    assert snap.partial_scan and {s.id: s.assessment_status for s in snap.sites}["site-a"] == "partial"
    snap2 = Collector(adapter(), checkpoint=cp).run()
    assert not snap2.partial_scan


def test_delta_query_on_rescan():
    fake = FakeGraph()
    a = adapter(fake)
    assert len(a.list_items("site-a")) == 3
    state = a.state
    fake.deleted = ["i00"]
    b = adapter(fake, state=state)
    n = len(fake.queries)
    assert [i.id for i in b.list_items("site-a")] == ["i01", "i02"]
    assert fake.queries[n] == "token=1"                        # re-scan starts from the stored deltaLink
    assert b.state["delta"]["site-a"].endswith("token=2")


def test_label_source_default_is_import_and_makes_no_call():
    fake = FakeGraph()
    a = adapter(fake)
    a.list_items("site-a")
    before = len(fake.calls)
    assert a.get_label("i00") is None and len(fake.calls) == before
    assert labels_from_adapter(a).status == "missing"
    with pytest.raises(WriteBlocked):
        a._send("POST", "/drives/drive-a/items/i00/extractSensitivityLabels")


def test_graph_extract_is_opt_in():
    a = adapter(graph_extract=True)
    list(a.list_containers())
    a.list_items("site-a")
    lab = a.get_label("i00")
    assert isinstance(lab, Label) and lab.source == "graph-extract" and lab.tier == "highly_confidential"
    ls = labels_from_adapter(a)
    assert ls.status == "fresh" and len(ls.item_labels) == 3


def test_core_scores_graph_shaped_data():
    a = adapter()
    snap = Collector(a).run()
    labels = LabelSet(status="fresh", catalogue={"lbl-c": Label("lbl-c", "Confidential", "confidential")},
                      item_labels={"i00": "lbl-c", "i01": "lbl-c", "i02": "lbl-c"})
    res = Engine(load_ruleset()).assess(snap, labels)
    rules = {(f.rule_id, f.target_id) for f in res.findings}
    assert ("R001", "site-a") in rules            # EEEU on the site root
    assert ("R002", "i02") in rules               # organization link
    assert ("R005", "i01") in rules               # guest with unknown sign-in is treated as stale


def test_adapter_absent_path(monkeypatch, capsys, tmp_path):
    import importlib
    import sys
    import m365cra
    assert "msal" not in sys.modules
    monkeypatch.setattr(graph_mod, "graph_extra_available", lambda: False)
    cfg = tmp_path / "graph.yaml"
    cfg.write_text(json.dumps(CFG))
    rc = main(["assess", "--source", "graph", "--graph-config", str(cfg), "--out", str(tmp_path / "o")])
    assert rc == 2
    err = capsys.readouterr().err
    assert "pip install 'm365cra[graph]'" in err and "Not falling back" in err
    assert not (tmp_path / "o").exists()                # no silent fixture run
    with pytest.raises(AdapterUnavailable):
        graph_mod.load_graph_adapter(cfg)
