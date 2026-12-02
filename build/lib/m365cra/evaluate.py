"""Measure rule precision and recall against the planted ground truth."""
from __future__ import annotations

import json
from pathlib import Path

from m365cra.classify.labels import load_purview_export
from m365cra.collector.fixtures import REPO_FIXTURES, FixtureAdapter
from m365cra.collector.run import Collector
from m365cra.scoring.engine import Engine
from m365cra.scoring.rules import load_ruleset


def evaluate(fixtures=None) -> dict:
    root = Path(fixtures or REPO_FIXTURES)
    truth = json.loads((root / "ground-truth.json").read_text())
    snap = Collector(FixtureAdapter(path=root)).run()
    rs = load_ruleset()
    labels = load_purview_export(root / "labels-purview.json", snap.as_of, rs.limits["label_max_age_days"])
    a = Engine(rs).assess(snap, labels)
    got = {(f.rule_id, f.target_id) for f in a.findings}
    exp = {(r["rule_id"], r["target_id"]) for r in truth["expected_findings"]}
    per_rule = {}
    for rid in sorted({r for r, _ in exp | got}):
        e = {p for p in exp if p[0] == rid}
        g = {p for p in got if p[0] == rid}
        tp = len(e & g)
        per_rule[rid] = {"expected": len(e), "found": len(g), "tp": tp,
                         "precision": tp / len(g) if g else 0.0, "recall": tp / len(e) if e else 0.0}
    tp = len(exp & got)
    decoys = [(d["rule_id"], d["target_id"]) for d in truth["decoys"]]
    return {"ruleset": rs.stamp, "seed": truth["seed"], "per_rule": per_rule,
            "total": {"expected": len(exp), "found": len(got), "tp": tp,
                      "precision": tp / len(got) if got else 0.0, "recall": tp / len(exp) if exp else 0.0},
            "missed": sorted(exp - got), "unexpected": sorted(got - exp),
            "decoys": len(decoys), "decoys_fired": sorted(set(decoys) & got)}
