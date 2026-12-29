"""Read-only API over the saved results, plus the built dashboard."""
import csv
import io
import json
import statistics
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dqf.settings import ROOT  # noqa: E402
from dqf.store import connect  # noqa: E402

app = FastAPI(title="Data Quality Framework API", version="1.0.0")
DIST = ROOT / "web" / "dist"


def rows(sql: str, args=()) -> list:
    with connect() as con:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def decode(items: list, *keys) -> list:
    for i in items:
        for k in keys:
            if i.get(k):
                i[k] = json.loads(i[k])
    return items


def latest(dataset: str, mode: str = "batch") -> dict:
    found = rows("SELECT * FROM runs WHERE dataset=? AND mode=? AND status='success' ORDER BY started_at DESC LIMIT 1", (dataset, mode))
    if not found:
        raise HTTPException(404, f"No finished {mode} run for {dataset}")
    return decode(found, "info")[0]


def dimensions(run_id: str) -> list:
    return rows("SELECT phase, dimension, checked, failed, score FROM dimension_scores WHERE run_id=?", (run_id,))


@app.get("/api/overview")
def overview():
    out = []
    for d in decode(rows("SELECT * FROM datasets ORDER BY name"), "info"):
        try:
            run = latest(d["name"])
        except HTTPException:
            continue
        top = rows("""SELECT r.rule_id, u.description, u.severity, u.dimension, r.checked, r.failed FROM rule_results r
                      JOIN rules u ON u.rule_id=r.rule_id AND u.dataset=? AND u.version=?
                      WHERE r.run_id=? AND r.phase='before' AND r.failed>0 ORDER BY r.failed DESC LIMIT 6""",
                   (d["name"], run["rules_version"], run["run_id"]))
        out.append({"name": d["name"], "title": d["info"]["title"], "run": run, "dimensions": dimensions(run["run_id"]), "top_rules": top})
    runs = rows("""SELECT run_id, dataset, mode, status, started_at, duration_s, rows_in, rows_quarantined, score_before, score_after, error
                   FROM runs ORDER BY started_at DESC LIMIT 15""")
    return {"datasets": out, "runs": runs}


@app.get("/api/datasets/{name}/profile")
def get_profile(name: str):
    run = latest(name)
    data = decode(rows("SELECT phase, column_name, position, stats FROM profiles WHERE run_id=? ORDER BY position", (run["run_id"],)), "stats")
    return {"run_id": run["run_id"], "columns": data}


@app.get("/api/datasets/{name}/rules")
def get_rules(name: str):
    run = latest(name)
    data = decode(rows("""SELECT u.rule_id, u.type, u.dimension, u.severity, u.columns, u.description, u.definition,
                 b.checked, b.failed, a.checked AS checked_after, a.failed AS failed_after FROM rules u
                 JOIN rule_results b ON b.rule_id=u.rule_id AND b.run_id=? AND b.phase='before'
                 JOIN rule_results a ON a.rule_id=u.rule_id AND a.run_id=? AND a.phase='after'
                 WHERE u.dataset=? AND u.version=? ORDER BY u.rule_id""", (run["run_id"], run["run_id"], name, run["rules_version"])), "columns")
    return {"run": run, "rules": data, "schema": rows("SELECT * FROM schema_checks WHERE run_id=?", (run["run_id"],))}


def quarantine_rows(name: str, rule: str | None, search: str | None) -> tuple:
    run = latest(name)
    data = decode(rows("SELECT row_id, rules, record FROM quarantine_samples WHERE run_id=? ORDER BY row_id", (run["run_id"],)), "rules", "record")
    if rule:
        data = [d for d in data if rule in d["rules"]]
    if search:
        s = search.lower()
        data = [d for d in data if any(s in str(v).lower() for v in d["record"].values())]
    return run, data


@app.get("/api/datasets/{name}/quarantine")
def get_quarantine(name: str, rule: str | None = None, search: str | None = None, page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100)):
    run, data = quarantine_rows(name, rule, search)
    return {"total_quarantined": run["rows_quarantined"], "matching": len(data), "page": page, "size": size, "rows": data[(page - 1) * size:page * size]}


@app.get("/api/datasets/{name}/quarantine.csv")
def export_quarantine(name: str, rule: str | None = None, search: str | None = None):
    _, data = quarantine_rows(name, rule, search)
    buf = io.StringIO()
    if data:
        w = csv.writer(buf)
        w.writerow(["failed_rules", *data[0]["record"]])
        for d in data:
            w.writerow([" ".join(d["rules"]), *d["record"].values()])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}_quarantine_sample.csv"'})


@app.get("/api/datasets/{name}/compare")
def compare(name: str):
    run = latest(name)
    nulls = {}
    for p in decode(rows("SELECT phase, column_name, stats FROM profiles WHERE run_id=? ORDER BY position", (run["run_id"],)), "stats"):
        nulls.setdefault(p["column_name"], {})[p["phase"]] = p["stats"]["null_pct"]
    return {"run": run, "dimensions": dimensions(run["run_id"]), "nulls": nulls}


@app.get("/api/datasets/{name}/lineage")
def lineage(name: str, mode: str = "batch"):
    run = latest(name, mode)
    return {"run": run, "graph": json.loads(rows("SELECT graph FROM lineage WHERE run_id=?", (run["run_id"],))[0]["graph"])}


@app.get("/api/catalog")
def catalog():
    return decode(rows("SELECT * FROM datasets ORDER BY name"), "info")


@app.get("/api/stream")
def stream():
    runs = decode(rows("SELECT * FROM runs WHERE mode='stream' ORDER BY started_at DESC LIMIT 1"), "info")
    if not runs:
        return {"run": None, "batches": []}
    run = runs[0]
    batches = decode(rows("SELECT * FROM stream_batches WHERE run_id=? ORDER BY batch_id", (run["run_id"],)), "failures")
    names = {r["rule_id"]: r["description"] for r in rows("SELECT rule_id, description FROM rules WHERE dataset=? AND version=?", (run["dataset"], run["rules_version"]))}
    return {"run": run, "batches": batches, "rules": names}


@app.get("/api/benchmarks")
def benchmarks():
    groups = {}
    for r in rows("SELECT threads, rows, seconds FROM benchmarks"):
        groups.setdefault((r["rows"], r["threads"]), []).append(r["seconds"])
    out = []
    for (n, t), secs in sorted(groups.items()):
        mean = statistics.mean(secs)
        base = groups.get((n, 1))
        speedup = statistics.mean(base) / mean if base else None
        out.append({"rows": n, "threads": t, "seconds": mean, "runs": len(secs), "min": min(secs), "max": max(secs),
                    "rows_per_s": n / mean, "speedup": speedup, "efficiency": speedup / t if speedup else None})
    return out


@app.get("/api/accuracy")
def accuracy():
    return rows("SELECT * FROM accuracy ORDER BY dataset, detectable DESC, error_type")


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(DIST / "index.html")
