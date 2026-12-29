"""Streaming pipeline. Real March 2025 taxi records arrive as small files and are checked by the batch rule engine."""
import json
import os
import shutil
import threading
import time

from pyspark.sql import functions as F

from .config import load_dataset, load_framework
from .engine import annotate, fingerprint, load_references, measure
from .governance import save_rules
from .ingest import conform, check_schema
from .scoring import dimension_scores, overall_score
from .settings import DATA, ROOT, get_spark
from .store import connect, now, save_measure, upsert

BASE = DATA / "stream"

#It cuts the March file into 12 small files
def prepare_feed(spark, cfg) -> list:
    """Cut the source file into small Parquet files that the producer releases one at a time."""
    feed = BASE / "feed"
    wanted = cfg["files"] * cfg["rows_per_file"]
    stamp = feed / "_config.json"
    if stamp.exists() and json.loads(stamp.read_text()) == cfg:
        return sorted(feed.glob("*.parquet"))
    shutil.rmtree(feed, ignore_errors=True)
    feed.mkdir(parents=True)
    # Take evenly spaced blocks, in file order, so the feed covers the whole month.
    source = spark.read.parquet((ROOT / cfg["source"]).as_posix())
    total = source.count()
    step = total // cfg["files"]
    stage = BASE / "feed_stage"
    numbered = source.coalesce(1).withColumn("_n", F.monotonically_increasing_id())
    (numbered.withColumn("_part", F.floor(F.col("_n") / step).cast("int"))
     .where((F.col("_part") < cfg["files"]) & (F.col("_n") % step < cfg["rows_per_file"])).drop("_n")
     .write.mode("overwrite").partitionBy("_part").parquet(stage.as_posix()))
    stem = (ROOT / cfg["source"]).stem
    for i in range(cfg["files"]):
        part = next((stage / f"_part={i}").glob("*.parquet"))
        shutil.move(str(part), str(feed / f"{stem}_part_{i:02d}.parquet"))
    shutil.rmtree(stage)
    stamp.write_text(json.dumps(cfg))
    print(f"  prepared {cfg['files']} files, up to {wanted:,} of {total:,} source rows", flush=True)
    return sorted(feed.glob("*.parquet"))


def produce(files, landing, seconds, stop) -> None:                                                                                                              #"It drops one small file into a folder every 3 seconds, like a live source.
    for f in files:
        if stop.is_set():
            return
        target = landing / f.name
        if not target.exists():
            tmp = BASE / f".{f.name}"
            shutil.copyfile(f, tmp)
            os.replace(tmp, target)  # atomic, so Spark never sees a half-written file
            stop.wait(seconds)


def run_stream(resume: bool = False, stop_after: int | None = None) -> str:
    fw = load_framework()
    cfg = fw["stream"]
    ds = load_dataset(cfg["dataset"])
    spark = get_spark("dqf-stream", shuffle=4)
    landing, state, out = BASE / "landing", BASE / "state.json", BASE / "output"
    files = prepare_feed(spark, cfg)

    if resume and state.exists():
        run_id = json.loads(state.read_text())["run_id"]
    else:
        for d in (landing, BASE / "checkpoint", BASE / "seen", out):
            shutil.rmtree(d, ignore_errors=True)
        run_id = f"stream-{time.strftime('%Y%m%d-%H%M%S')}"
        state.write_text(json.dumps({"run_id": run_id}))
    landing.mkdir(parents=True, exist_ok=True)
    print(f"[stream] run {run_id}", flush=True)

    raw_schema = spark.read.parquet(files[0].as_posix()).schema
    checks = check_schema({f.name: f.dataType.simpleString() for f in raw_schema}, ds, False)
    refs = load_references(spark, ds)
    unique_rule = next(r for r in ds.rules if r.type == "unique")
    with connect() as con:
        save_rules(con, ds)
        started = con.execute("SELECT started_at FROM runs WHERE run_id=?", (run_id,)).fetchone()
        started = started[0] if started else now()
        upsert(con, "runs", {"run_id": run_id, "dataset": ds.name, "mode": "stream", "status": "running", "started_at": started,
                             "rules_version": ds.version, "spark_version": spark.version})
    stop = threading.Event()

    def handle(batch, batch_id):
        t0 = time.time()
        named = batch.withColumn("_source_file", F.regexp_extract("_path", "[^/]+$", 0))
        typed = conform(named, ds, checks).withColumn("_row_id", F.lit(batch_id * 10**12) + F.monotonically_increasing_id()).persist()
        try:
            # Compare only with earlier batches, so a retried batch does not see its own records.
            seen = None
            earlier = [(BASE / "seen" / f"batch_{i}").as_posix() for i in range(batch_id) if (BASE / "seen" / f"batch_{i}").exists()]
            if earlier:
                seen = spark.read.parquet(*earlier)
            target = out / f"batch_{batch_id}"
            (annotate(typed, ds, refs, seen)
             .withColumn("_status", F.when(F.size("_errors") > 0, "quarantine").otherwise("clean"))
             .write.mode("overwrite").partitionBy("_status").parquet(target.as_posix()))
            typed.select(fingerprint(unique_rule.columns).alias("_fp")).distinct().write.mode("overwrite").parquet(
                (BASE / "seen" / f"batch_{batch_id}").as_posix())
            m = measure(spark.read.parquet(target.as_posix()), ds)
            if m["rows"] != typed.count():
                raise RuntimeError(f"Batch {batch_id} does not balance")
            score = overall_score(dimension_scores(ds.rules, m["rules"]), fw["weights"])
            with connect() as con:
                upsert(con, "stream_batches", {
                    "run_id": run_id, "batch_id": batch_id, "finished_at": now(), "rows_in": m["rows"],
                    "rows_clean": m["rows"] - m["quarantined"], "rows_quarantined": m["quarantined"], "rows_warned": m["warned"],
                    "score": score, "duration_s": round(time.time() - t0, 2), "failures": m["rules"],
                })
            print(f"  batch {batch_id}: in {m['rows']:,} | quarantined {m['quarantined']:,} | score {score:.2f} | {time.time() - t0:.1f} s", flush=True)
        finally:
            typed.unpersist()

    stream = (spark.readStream.schema(raw_schema).option("maxFilesPerTrigger", 1).parquet(landing.as_posix())
              .select("*", F.col("_metadata.file_path").alias("_path")))
    producer = threading.Thread(target=produce, args=(files, landing, cfg["seconds_between_files"], stop), daemon=True)
    producer.start()
    query = (stream.writeStream.foreachBatch(handle).option("checkpointLocation", (BASE / "checkpoint").as_posix())
             .trigger(processingTime="1 second").start())
    goal = stop_after or len(files)
    try:
        while query.isActive:
            query.awaitTermination(1)
            with connect() as con:
                done = con.execute("SELECT COUNT(*) FROM stream_batches WHERE run_id=?", (run_id,)).fetchone()[0]
            if done >= goal:
                break
        if query.exception():
            raise RuntimeError(str(query.exception())[:1500])
    finally:
        stop.set()
        query.stop()
        producer.join(10)
        finish(run_id, ds, fw, spark.version, started, complete=goal == len(files))
    return run_id


def finish(run_id, ds, fw, spark_version, started, complete) -> None:
    """Add up all batches. The clean score comes from removing the quarantined rows' failures."""
    with connect() as con:
        rows = con.execute("SELECT * FROM stream_batches WHERE run_id=? ORDER BY batch_id", (run_id,)).fetchall()
        totals = {r.id: {"checked": 0, "failed": 0} for r in ds.rules}
        for row in rows:
            for rid, v in json.loads(row["failures"]).items():
                totals[rid]["checked"] += v["checked"]
                totals[rid]["failed"] += v["failed"]
        dims = dimension_scores(ds.rules, totals)
        save_measure(con, run_id, "before", totals, dims)
        n_in, n_clean, n_bad = (sum(r[k] for r in rows) for k in ("rows_in", "rows_clean", "rows_quarantined"))
        upsert(con, "runs", {
            "run_id": run_id, "dataset": ds.name, "mode": "stream", "status": "success" if complete and rows else "stopped",
            "started_at": started, "finished_at": now(), "duration_s": round(sum(r["duration_s"] for r in rows), 1),
            "rows_in": n_in, "rows_clean": n_clean, "rows_quarantined": n_bad, "rows_warned": sum(r["rows_warned"] for r in rows),
            "score_before": overall_score(dims, fw["weights"]) if rows else None, "rules_version": ds.version,
            "spark_version": spark_version, "info": json.dumps({"batches": len(rows)}),
        })
        upsert(con, "lineage", {"run_id": run_id, "graph": {
            "nodes": [
                {"id": "src", "label": fw["stream"]["source"].split("/")[-1], "layer": 0, "kind": "source", "rows": n_in, "detail": ds.raw["source_url"]},
                {"id": "feed", "label": "File producer", "layer": 1, "kind": "process", "rows": n_in, "detail": "Releases one small file at a time"},
                {"id": "stream", "label": "Structured Streaming", "layer": 2, "kind": "process", "rows": n_in, "detail": f"{len(rows)} micro-batches with checkpointing"},
                {"id": "ref", "label": "Reference: taxi_zones", "layer": 2, "kind": "reference", "rows": None, "detail": "data/raw/reference/taxi_zone_lookup.csv"},
                {"id": "rules", "label": "Rule engine", "layer": 3, "kind": "process", "rows": n_in, "detail": f"{len(ds.rules)} rules, version {ds.version}"},
                {"id": "clean", "label": "Clean data", "layer": 4, "kind": "dataset", "rows": n_clean, "detail": "data/stream/output"},
                {"id": "quarantine", "label": "Quarantine", "layer": 4, "kind": "quarantine", "rows": n_bad, "detail": "data/stream/output"},
            ],
            "edges": [
                {"from": "src", "to": "feed", "rows": n_in}, {"from": "feed", "to": "stream", "rows": n_in},
                {"from": "stream", "to": "rules", "rows": n_in}, {"from": "ref", "to": "rules", "rows": None},
                {"from": "rules", "to": "clean", "rows": n_clean}, {"from": "rules", "to": "quarantine", "rows": n_bad},
            ]}})
    print(f"  total in {n_in:,} | clean {n_clean:,} | quarantined {n_bad:,}", flush=True)























































"""In batch, all the data is processed together. In streaming, data arrives in small parts and each part is checked as it comes.

First, we cut the March taxi file into 12 small files. Then a producer drops one file into a folder every 3 seconds, to simulate live data.

Spark Structured Streaming watches this folder and picks up one new file at a time. This is called a micro-batch.

For each micro-batch, the handle function runs the same rule engine as the batch pipeline. It also compares the rows with earlier batches to find duplicates. Then it splits the rows into clean and quarantine, and saves the result, so the dashboard updates while the stream runs.

We also use a checkpoint, which remembers the progress. If the stream stops, it can continue from the same place.

At the end, the finish function adds up all the batches"""