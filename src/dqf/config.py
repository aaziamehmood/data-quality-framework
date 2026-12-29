"""Loads and checks dataset configuration."""
import hashlib
from dataclasses import dataclass, field

import yaml

from .settings import CONFIG

DIMENSIONS = ("completeness", "validity", "consistency", "uniqueness", "referential")
RULE_TYPES = ("not_null", "expr", "unique", "reference")


@dataclass(frozen=True)
class Rule:
    id: str
    type: str
    dimension: str
    severity: str
    columns: list
    description: str
    expr: str | None = None
    when: str | None = None
    reference: str | None = None


@dataclass
class Dataset:
    name: str
    raw: dict
    columns: list
    rules: list
    references: dict
    version: str
    files: list = field(default_factory=list)

    @property
    def business_columns(self):
        return [c["name"] for c in self.columns]


def load_framework() -> dict:
    return yaml.safe_load((CONFIG / "framework.yaml").read_text(encoding="utf-8"))


def parse_dataset(text: str) -> Dataset:
    raw = yaml.safe_load(text)
    rules = [Rule(**r) for r in raw["rules"]]
    names = {c["name"] for c in raw["columns"]}
    seen = set()
    for r in rules:
        if r.id in seen:
            raise ValueError(f"Duplicate rule id {r.id}")
        seen.add(r.id)
        if r.type not in RULE_TYPES or r.dimension not in DIMENSIONS or r.severity not in ("error", "warning"):
            raise ValueError(f"Rule {r.id} has an unknown type, dimension or severity")
        if missing := set(r.columns) - names:
            raise ValueError(f"Rule {r.id} uses unknown columns {missing}")
        if r.type == "expr" and not r.expr:
            raise ValueError(f"Rule {r.id} needs an expr")
        if r.type == "reference" and r.reference not in raw.get("references", {}):
            raise ValueError(f"Rule {r.id} uses an unknown reference")
    version = hashlib.sha256(text.encode()).hexdigest()[:10]
    return Dataset(raw["name"], raw, raw["columns"], rules, raw.get("references", {}), version, raw["files"])


def load_dataset(name: str) -> Dataset:
    return parse_dataset((CONFIG / f"{name}.yaml").read_text(encoding="utf-8"))


def dataset_names() -> list:
    return sorted(p.stem for p in CONFIG.glob("*.yaml") if p.stem != "framework")



















































"""rules are written in YAML files, and this file loads them into Python. Before using them, it checks for mistakes, like two rules with the same ID, a wrong rule type, or a column that does not exist. If there is a mistake, it stops with a clear error before any data is processed. It also makes a version number from the file, so if any rule changes, the version changes too"""