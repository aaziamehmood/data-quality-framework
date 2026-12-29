"""Batch pipeline: ingest, profile, validate, split, re-check the clean data and record everything.   yeh manager file hai, baqi files ko order mein bulati hai"""
import json
import shutil
import time
import uuid

from pyspark.sql import functions as F

from .config import load_dataset, load_framework
from .engine import annotate, load_references, measure
from .governance import batch_lineage, save_catalog, save_rules
from .ingest import ingest
from .profiling import profile
from .scoring import dimension_scores, overall_score
from .settings import DATA, ROOT, get_spark
from .store import connect, now, save_measure, upsert


def split_write(annotated, target) -> None:
    """Write clean and quarantined rows in one pass, into _status folders."""
    (annotated.withColumn("_status", F.when(F.size("_errors") > 0, "quarantine").otherwise("clean"))
     .write.mode("overwrite").partitionBy("_status").parquet(target.as_posix()))


def publish(staging, name: str) -> dict:
    """Swap the new output into data/clean and data/quarantine once it is complete."""
    paths = {}
    for status in ("clean", "quarantine"):
        final = DATA / status / name
        shutil.rmtree(final, ignore_errors=True)
        final.parent.mkdir(parents=True, exist_ok=True)
        part = staging / f"_status={status}"
        if part.exists():
            shutil.move(str(part), str(final))
        paths[status] = final
    shutil.rmtree(staging, ignore_errors=True)
    return paths


def sample_quarantine(quarantined, ds, per_rule: int) -> list:
    """Up to `per_rule` example records for every error rule."""
    picked = {}
    for r in ds.rules:
        if r.severity == "error":
            for row in quarantined.where(F.array_contains("_errors", r.id)).limit(per_rule).collect():
                picked[row["_row_id"]] = row
    return [{
        "row_id": rid, "rules": list(row["_errors"]) + list(row["_warnings"]),
        "record": {c: row[c] for c in ds.business_columns} | {"_source_file": row["_source_file"]},
    } for rid, row in picked.items()]


def run_batch(name: str, spark=None) -> str:
    ds, fw = load_dataset(name), load_framework()
    spark = spark or get_spark(f"dqf-batch-{name}")
    run_id = f"{name}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
    start, started = time.time(), now()
    base = {"run_id": run_id, "dataset": name, "mode": "batch", "started_at": started, "rules_version": ds.version,
            "spark_version": spark.version}
    with connect() as con:
        upsert(con, "runs", {**base, "status": "running"})
    timings, mark = {}, time.time()

    def lap(step):
        nonlocal mark
        timings[step] = round(time.time() - mark, 1)
        print(f"  {step}: {timings[step]} s", flush=True)
        mark = time.time()

    try:
        print(f"[{name}] run {run_id}", flush=True)
        bronze, checks, sources = ingest(spark, ds)
        lap("ingest and schema check")
        profile_before = profile(bronze, ds.business_columns, fw["profile_sample_rows"])
        lap("profile raw data")

        refs = load_references(spark, ds, bronze)
        staging = DATA / "staging" / name
        split_write(annotate(bronze, ds, refs), staging)
        before = measure(spark.read.parquet(staging.as_posix()), ds)
        paths = publish(staging, name)
        lap("validate and split")

        clean = spark.read.parquet(paths["clean"].as_posix()).drop("_errors", "_warnings")
        # Independent check: the same rules run again from scratch on the clean output.
        after = measure(annotate(clean, ds, refs), ds)
        lap("re-check clean data")
        profile_after = profile(clean, ds.business_columns, fw["profile_sample_rows"])
        lap("profile clean data")

        rows_in, rows_bad, rows_clean = before["rows"], before["quarantined"], after["rows"]
        source_rows = sum(s["rows"] for s in sources)
        if not (source_rows == rows_in == rows_clean + rows_bad):
            raise RuntimeError(f"Rows do not balance: source {source_rows}, checked {rows_in}, clean {rows_clean}, quarantined {rows_bad}")
        if after["quarantined"]:
            raise RuntimeError(f"{after['quarantined']} clean rows fail an error rule")

        samples = []
        if rows_bad:
            samples = sample_quarantine(spark.read.parquet(paths["quarantine"].as_posix()), ds, fw["quarantine_samples_per_rule"])
        lap("sample quarantine")
        dims_b, dims_a = dimension_scores(ds.rules, before["rules"]), dimension_scores(ds.rules, after["rules"])
        rel = {k: v.relative_to(ROOT).as_posix() for k, v in paths.items()} | {"bronze": f"data/bronze/{name}"}
        with connect() as con:
            save_rules(con, ds)
            save_measure(con, run_id, "before", before["rules"], dims_b)
            save_measure(con, run_id, "after", after["rules"], dims_a)
            for phase, prof in (("before", profile_before), ("after", profile_after)):
                for p in prof:
                    upsert(con, "profiles", {"run_id": run_id, "phase": phase, **p})
            for c in checks:
                upsert(con, "schema_checks", {"run_id": run_id, **c})
            for s in samples:
                upsert(con, "quarantine_samples", {"run_id": run_id, **s})
            upsert(con, "lineage", {"run_id": run_id, "graph": batch_lineage(ds, sources, rows_in, rows_clean, rows_bad, rel)})
            save_catalog(con, ds, [
                {"layer": "bronze", "path": rel["bronze"], "rows": rows_in},
                {"layer": "clean", "path": rel["clean"], "rows": rows_clean},
                {"layer": "quarantine", "path": rel["quarantine"], "rows": rows_bad},
            ])
            upsert(con, "runs", {
                **base, "status": "success", "finished_at": now(), "duration_s": round(time.time() - start, 1),
                "rows_in": rows_in, "rows_clean": rows_clean, "rows_quarantined": rows_bad, "rows_warned": before["warned"],
                "score_before": overall_score(dims_b, fw["weights"]), "score_after": overall_score(dims_a, fw["weights"]),
                "info": json.dumps({"sources": sources, "timings": timings}),
            })
        print(f"  in {rows_in:,} | clean {rows_clean:,} | quarantined {rows_bad:,} | score "
              f"{overall_score(dims_b, fw['weights']):.2f} -> {overall_score(dims_a, fw['weights']):.2f}", flush=True)
        return run_id
    except Exception as exc:
        with connect() as con:
            upsert(con, "runs", {**base, "status": "failed", "finished_at": now(),
                                 "duration_s": round(time.time() - start, 1), "error": str(exc)[:2000]})
        raise






































"""Sir, this file is our batch pipeline. It runs the complete process from start to end, by calling the other files in order.

First, it reads the raw data, checks the schema and saves it as Bronze. Then it profiles the raw data, meaning it studies every column.

Next, it calls our rule engine to check every row. If a row has even one error, it goes to quarantine. Otherwise, it goes to clean.

Then we run the same rules again on the clean data, to confirm that no error is left. We also profile the clean data, so we can compare before and after.

After that, there is a safety check: clean rows plus quarantine rows must equal the total rows. If not, the pipeline stops with an error, so no row is lost silently.

At the end, it calculates the scores and saves everything in the SQLite database, and the dashboard shows it from there."""