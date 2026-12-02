"""Load and pin a versioned YAML rule-set."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

RULES_DIR = Path(__file__).parent / "rules"
DEFAULT_RULESET = "northwind-v1"


@dataclass(frozen=True)
class RuleSet:
    name: str
    version: str
    weights: dict
    severity: dict
    limits: dict
    rules: tuple

    @property
    def stamp(self) -> str:
        return f"{self.name}@{self.version}"

    def rule(self, rule_id: str) -> dict:
        return next(r for r in self.rules if r["id"] == rule_id)


def load_ruleset(name_or_path: str = DEFAULT_RULESET) -> RuleSet:
    p = Path(name_or_path)
    if not p.suffix:
        p = RULES_DIR / f"{name_or_path}.yaml"
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    for key in ("ruleset", "version", "weights", "severity", "limits", "rules"):
        if key not in raw:
            raise ValueError(f"rule-set {p} is missing '{key}'")
    ids = [r["id"] for r in raw["rules"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate rule ids")
    return RuleSet(raw["ruleset"], str(raw["version"]), raw["weights"], raw["severity"],
                   raw["limits"], tuple(raw["rules"]))
