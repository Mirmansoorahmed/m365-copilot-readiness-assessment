"""Reusable SourceAdapter conformance checks (used by every adapter's tests)."""
from m365cra.collector.base import SourceAdapter
from m365cra.collector.errors import GrantMissing
from m365cra.model import Grant, Item, Link, Principal, Site


def check_adapter(adapter):
    assert isinstance(adapter, SourceAdapter)
    info = adapter.tenant_info()
    assert info["tenant"] and len(info["as_of"]) == 10
    sites = list(adapter.list_containers())
    assert sites and all(isinstance(s, Site) for s in sites)
    assert len({s.id for s in sites}) == len(sites)
    principals = list(adapter.list_principals())
    assert all(isinstance(p, Principal) for p in principals)
    readable = 0
    for s in sites:
        try:
            items = list(adapter.list_items(s.id))
        except GrantMissing:
            continue
        readable += 1
        assert all(isinstance(i, Item) and i.site_id == s.id for i in items)
        assert all(isinstance(g, Grant) for g in adapter.list_grants(s.id))
        assert all(isinstance(l, Link) for l in adapter.list_links(s.id))
    assert readable >= 1
    return sites
