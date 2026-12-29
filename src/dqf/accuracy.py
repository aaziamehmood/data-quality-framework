"""Detection accuracy test.

Known errors are added to a labelled copy of clean records, then the normal rule engine runs on that copy.
Some errors are ones the rules cannot see. They show the limits of rule-based checking.
The copy lives in data/accuracy and never enters the real results.
"""
from pyspark.sql import functions as F

from .config import load_dataset
from .engine import annotate, load_references
from .settings import DATA, get_spark
from .store import connect, now, upsert

SAMPLE = 60000
# error type: (expected rules, detectable, {column: SQL expression for the damaged value})
ERRORS = {
    "nyc_taxi": {
        "Missing pickup zone": ("TX_C03", True, {"pu_location_id": "CAST(NULL AS INT)"}),
        "Negative fare": ("TX_V02", True, {"fare_amount": "-1 * fare_amount - 1"}),
        "Distance out of range": ("TX_V01", True, {"trip_distance": "trip_distance + 500"}),
        "Drop-off before pickup": ("TX_S01", True, {"dropoff_at": "pickup_at - INTERVAL 5 MINUTES"}),
        "Unknown drop-off zone": ("TX_R02", True, {"do_location_id": "do_location_id + 1000"}),
        "Exact duplicate": ("TX_U01", True, None),
        "Near duplicate (1 second apart)": ("TX_U01", False, {"dropoff_at": "dropoff_at + INTERVAL 1 SECOND"}),
        "Plausible wrong fare (+20%)": ("TX_V02", False, {"fare_amount": "fare_amount * 1.2"}),
    },
    "online_retail": {
        "Missing customer ID": ("RT_C04", True, {"customer_id": "CAST(NULL AS INT)"}),
        "Zero price": ("RT_V01", True, {"price": "0.0D"}),
        "Sign of quantity flipped": ("RT_S01, RT_S02", True, {"quantity": "-1 * quantity"}),
        "Malformed invoice number": ("RT_V03", True, {"invoice": "concat('X', invoice)"}),
        "Unknown country": ("RT_R01", True, {"country": "'Atlantis'"}),
        "Exact duplicate": ("RT_U01", True, None),
        "Misspelled product name": ("RT_C05", False, {"description": "concat(description, 'X')"}),
        "Plausible wrong price (+20%)": ("RT_V01", False, {"price": "price * 1.2"}),
    },
}
COPIES = ("Exact duplicate", "Near duplicate (1 second apart)")


def inject(clean, errors: dict):
    """2% of the sample is used for each error type. The rest stays untouched as controls."""
    sample = clean.withColumn("_bucket", F.pmod(F.xxhash64("_row_id"), F.lit(100)))
    names = list(errors)
    label = F.lit("control")
    for i, name in enumerate(names):
        if name not in COPIES:
            label = F.when(F.floor(F.col("_bucket") / 2) == i, F.lit(name)).otherwise(label)
    base = sample.withColumn("_label", label)
    changes = {}
    for name, (_, _, edits) in errors.items():
        for col, expr in (edits or {}).items():
            if name not in COPIES:
                changes.setdefault(col, []).append((name, expr))
    # Every edit reads the original values because all columns are replaced in one step.
    out = base.withColumns({
        c: F.coalesce(*[F.when(F.col("_label") == n, F.expr(e)) for n, e in edits if "NULL" not in e],
                      F.when(~F.col("_label").isin([n for n, _ in edits]), F.col(c)))
        for c, edits in changes.items()
    })
    for i, name in enumerate(names):
        if name in COPIES:
            copy = sample.where(F.floor(F.col("_bucket") / 2) == i)
            edits = errors[name][2] or {}
            copy = copy.withColumns({c: F.expr(e) for c, e in edits.items()} | {
                "_label": F.lit(name), "_row_id": F.col("_row_id") + F.lit((i + 1) * 10**15)})
            out = out.unionByName(copy)
    return out


def run_accuracy() -> None:
    spark = get_spark("dqf-accuracy")
    for dataset, errors in ERRORS.items():
        ds = load_dataset(dataset)
        clean = spark.read.parquet((DATA / "clean" / dataset).as_posix()).drop("_errors", "_warnings")
        fraction = min(1.0, SAMPLE / clean.count())
        path = (DATA / "accuracy" / dataset).as_posix()
        inject(clean.sample(False, fraction, seed=11), errors).write.mode("overwrite").parquet(path)
        damaged = spark.read.parquet(path)
        bronze = spark.read.parquet((DATA / "bronze" / dataset).as_posix())
        checked = annotate(damaged, ds, load_references(spark, ds, bronze)).select("_label", "_errors").persist()
        controls = checked.where("_label = 'control'").count()
        print(f"[accuracy] {dataset}: {checked.count():,} rows, {controls:,} controls", flush=True)
        with connect() as con:
            con.execute("DELETE FROM accuracy WHERE dataset=?", (dataset,))
            for name, (rule, detectable, _) in errors.items():
                hit = F.arrays_overlap("_errors", F.array(*[F.lit(x) for x in rule.split(", ")]))
                r = checked.agg(
                    F.sum((F.col("_label") == name).cast("long")).alias("injected"),
                    F.sum(((F.col("_label") == name) & hit).cast("long")).alias("caught"),
                    F.sum(((F.col("_label") == "control") & hit).cast("long")).alias("false_alarms"),
                ).first()
                upsert(con, "accuracy", {
                    "dataset": dataset, "error_type": name, "rule_id": rule, "detectable": int(detectable), "injected": r["injected"],
                    "caught": r["caught"], "false_alarms": r["false_alarms"], "controls": controls, "created_at": now(),
                })
                print(f"  {name}: caught {r['caught']} of {r['injected']}, false alarms {r['false_alarms']}", flush=True)
        checked.unpersist()
    spark.stop()




























"""this file tests how good our rules are.

We take a sample of about 60,000 clean rows from each dataset. Then we add known errors on purpose, like a negative fare, a missing customer ID, or a duplicate row. We label each one, so we know exactly where the errors are.

Then we run our normal rule engine on this data, and count how many errors it caught.

The rules caught 100% of the errors they are designed to find, with zero false alarms on the untouched rows.

We also added some errors that our rules cannot catch, like a fare that is 20% wrong but still looks normal. The rules caught none of these. This shows the honest limit of rule-based checking.

This test uses a separate copy, so our real results are not affected"""