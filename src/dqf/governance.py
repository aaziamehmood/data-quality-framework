"""Lineage graphs and the metadata catalog."""
from .config import Dataset
from .store import now, upsert


def save_rules(con, ds: Dataset) -> None:
    for r in ds.rules:
        definition = {"not_null": "value is not null or blank", "unique": "first copy is kept, later copies fail",
                      "reference": f"value exists in {r.reference}"}.get(r.type, r.expr)
        if r.when:
            definition += f"  [when {r.when}]"
        upsert(con, "rules", {
            "dataset": ds.name, "version": ds.version, "rule_id": r.id, "type": r.type, "dimension": r.dimension,
            "severity": r.severity, "columns": list(r.columns), "description": r.description, "definition": definition,
        })


def save_catalog(con, ds: Dataset, outputs: list) -> None:
    used = {}
    for r in ds.rules:
        for c in r.columns:
            used.setdefault(c, []).append(r.id)
    info = {k: ds.raw[k] for k in ("title", "description", "owner", "source_url", "license", "format")}
    info["columns"] = [{**c, "rules": used.get(c["name"], [])} for c in ds.columns]
    info["references"] = [{"name": k, "source": v.get("path") or "derived from the bronze data"} for k, v in ds.references.items()]
    info["outputs"] = outputs
    info["rules_version"] = ds.version
    upsert(con, "datasets", {"name": ds.name, "info": info, "updated_at": now()})


def batch_lineage(ds: Dataset, sources: list, rows: int, clean: int, quarantined: int, paths: dict) -> dict:
    nodes, edges = [], []

    def node(nid, label, layer, kind, rows=None, detail=""):
        nodes.append({"id": nid, "label": label, "layer": layer, "kind": kind, "rows": rows, "detail": detail})

    def edge(a, b, rows=None):
        edges.append({"from": a, "to": b, "rows": rows})

    node("ingest", "Ingest and schema check", 1, "process", rows, "Checks columns and types, then writes Parquet")
    for i, s in enumerate(sources):
        node(f"src{i}", s["file"], 0, "source", s["rows"], ds.raw["source_url"])
        edge(f"src{i}", "ingest", s["rows"])
    node("bronze", "Bronze data", 2, "dataset", rows, paths["bronze"])
    edge("ingest", "bronze", rows)
    node("rules", "Rule engine", 3, "process", rows, f"{len(ds.rules)} rules, version {ds.version}")
    edge("bronze", "rules", rows)
    for name, spec in ds.references.items():
        node(f"ref_{name}", f"Reference: {name}", 2, "reference", None, spec.get("path") or "Derived from bronze data")
        edge(f"ref_{name}", "rules")
    node("clean", "Clean data", 4, "dataset", clean, paths["clean"])
    node("quarantine", "Quarantine", 4, "quarantine", quarantined, paths["quarantine"])
    edge("rules", "clean", clean)
    edge("rules", "quarantine", quarantined)
    node("scores", "Quality scores", 5, "output", None, "Same rules run again on the clean data")
    edge("clean", "scores", clean)
    edge("bronze", "scores", rows)
    return {"nodes": nodes, "edges": edges}






































"""Governance means keeping a proper record of the data, so we can trust it and trace it.

It does three things. First, it saves all the rules with their version, so we know which rules produced each result.

Second, it saves the metadata, which means information about the data, like the owner, the license, the source link and the meaning of each column.

Third, it builds the lineage graph. It shows where the data came from and where it went: from the raw file to Bronze, then to the rule engine, and then to clean or quarantine. Each step also shows its number of rows.

All of this is saved in the database, and the dashboard shows it on the Lineage and Metadata pages"""