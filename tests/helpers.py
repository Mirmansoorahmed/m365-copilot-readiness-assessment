import json

from m365cra.classify.labels import load_purview_export
from m365cra.collector.fixtures import REPO_FIXTURES, FixtureAdapter
from m365cra.collector.run import Collector
from m365cra.scoring.engine import Engine
from m365cra.scoring.rules import load_ruleset

LABELS = REPO_FIXTURES / "labels-purview.json"
TRUTH = json.loads((REPO_FIXTURES / "ground-truth.json").read_text())


def assess(adapter=None, labels_path=LABELS, exceptions=(), ruleset=None):
    snap = Collector(adapter or FixtureAdapter()).run()
    rs = ruleset or load_ruleset()
    ls = load_purview_export(labels_path, snap.as_of, rs.limits["label_max_age_days"])
    return Engine(rs, exceptions).assess(snap, ls)
