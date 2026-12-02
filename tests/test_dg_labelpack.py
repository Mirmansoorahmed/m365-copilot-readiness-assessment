import json

import pytest

from helpers import assess
from m365cra.adapters import dg_labelpack
from m365cra.adapters.dg_labelpack import load_label_pack, tier_for, to_label
from m365cra.classify.labels import load_purview_export
from m365cra.collector.fixtures import REPO_FIXTURES, FixtureAdapter
from m365cra.collector.run import Collector
from m365cra.gate import decide
from m365cra.model import TIERS, UNKNOWN
from m365cra.scoring.engine import Engine
from m365cra.scoring.rules import load_ruleset

PACK = REPO_FIXTURES / "dg-label-pack.json"


def _assess_with(ls):
    snap = Collector(FixtureAdapter()).run()
    return Engine(load_ruleset()).assess(snap, ls)


def test_tag_prefix_mapping():
    assert tier_for(["pii.hr", "not_fit_for_ai"]) == "highly_confidential"
    assert tier_for(["confidential.finance"]) == "confidential"
    assert tier_for(["master.customer", "pii.contact"]) == "highly_confidential"   # highest wins
    assert tier_for(["fit_for_ai"]) == UNKNOWN                                    # no sensitivity tag


def test_import_matches_the_purview_result():
    ls = load_label_pack(PACK, "2026-11-30", 30)
    assert ls.status == "fresh" and ls.item_labels and ls.container_labels
    purview = load_purview_export(REPO_FIXTURES / "labels-purview.json", "2026-11-30", 30)
    a_dg, a_pv = _assess_with(ls), _assess_with(purview)
    assert {(f.rule_id, f.target_id) for f in a_dg.findings} == {(f.rule_id, f.target_id) for f in a_pv.findings}
    assert ({k: v["decision"] for k, v in decide(a_dg)["sites"].items()}
            == {k: v["decision"] for k, v in decide(a_pv)["sites"].items()})


def test_no_second_taxonomy():
    raw = json.loads(PACK.read_text())
    ls = load_label_pack(PACK, "2026-11-30", 30)
    pack_tags = {t for r in raw["labels"] for t in r["classification"]}
    for lab in ls.catalogue.values():
        assert set(lab.tags) <= pack_tags                     # tags kept verbatim from the pack
        assert lab.display_name == ", ".join(lab.tags)        # no names invented here
        assert lab.tier in TIERS
    src = open(dg_labelpack.__file__).read()
    for name in ("Highly Confidential", "General", "Secret"):
        assert f'"{name}"' not in src


def test_missing_and_stale_pack_fail_closed(tmp_path):
    missing = load_label_pack(tmp_path / "none.json", "2026-11-30", 30)
    assert missing.status == "missing"
    raw = json.loads(PACK.read_text())
    raw["generated_at"] = "1970-01-01T00:00:00Z"
    stale_p = tmp_path / "stale.json"
    stale_p.write_text(json.dumps(raw))
    for ls in (missing, load_label_pack(stale_p, "2026-11-30", 30)):
        g = decide(_assess_with(ls))
        assert all(d["decision"] in ("no-go", "not assessed") for d in g["sites"].values())


def test_malformed_pack_is_treated_as_missing(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps({"generated_at": "2026-11-27T05:00:00Z", "labels": [{"asset_id": "x"}]}))
    assert load_label_pack(p, "2026-11-30", 30).status == "missing"


def test_cli_accepts_label_pack(tmp_path):
    from m365cra.cli import main
    out = tmp_path / "o"
    assert main(["assess", "--label-pack", str(PACK), "--out", str(out), "--run-id", "dg"]) == 0
    run = json.loads((out / "run.json").read_text())
    assert run["meta"]["label_source"] == "dg-label-pack" and run["label_status"] == "fresh"
