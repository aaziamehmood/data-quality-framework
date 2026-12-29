"""Rule engine shared by batch, streaming, the accuracy test and the benchmark.

annotate() adds two array columns to a DataFrame:
  _errors    IDs of failed error rules (the record is quarantined)
  _warnings  IDs of failed warning rules (the record is kept and flagged)
"""
from functools import reduce

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from .config import Dataset, Rule
from .settings import ROOT

#this function loads our trusted lists
def load_references(spark: SparkSession, ds: Dataset, bronze: DataFrame | None = None) -> dict:
    refs = {}
    for name, spec in ds.references.items():
        if "path" in spec:
            raw = spark.read.option("header", True).csv((ROOT / spec["path"]).as_posix())
            refs[name] = raw.select(F.col(spec["key"]).cast(spec["type"]).alias("_k0")).dropna().distinct()
        elif bronze is not None:
            bronze.createOrReplaceTempView("bronze")
            ref = spark.sql(spec["sql"])
            refs[name] = ref.select(*[F.col(k).alias(f"_k{i}") for i, k in enumerate(spec["keys"])])
    return refs


def fingerprint(columns: list):
    """64-bit hash of the values. Null flags are included because xxhash64 skips nulls."""
    return F.xxhash64(*[F.col(c) for c in columns], *[F.col(c).isNull() for c in columns])


def applicable(rule: Rule):
    """Rows a rule can judge. A null is the job of a completeness rule, so other rules skip it."""
    if rule.type in ("not_null", "unique"):
        cond = F.lit(True)
    else:
        cond = reduce(lambda a, b: a & b, [F.col(c).isNotNull() for c in rule.columns])
    if rule.when:
        cond = cond & F.coalesce(F.expr(rule.when), F.lit(False))
    return cond


def annotate(df: DataFrame, ds: Dataset, refs: dict, seen: DataFrame | None = None) -> DataFrame:
    """Evaluate every rule. `df` needs a unique _row_id. `seen` holds fingerprints of earlier batches."""
    columns = df.columns
    fails = {}
    for i, rule in enumerate(ds.rules):
        flag = f"_f{i}"
        if rule.type == "not_null":
            col = rule.columns[0]
            blank = F.trim(F.col(col)) == "" if dict(df.dtypes)[col] == "string" else F.lit(False)
            fails[rule.id] = F.col(col).isNull() | blank
        elif rule.type == "expr":
            fails[rule.id] = applicable(rule) & ~F.coalesce(F.expr(rule.expr), F.lit(False))
        elif rule.type == "unique":
            keyed = df.withColumn("_fp", fingerprint(rule.columns))
            repeats = (
                keyed.groupBy("_fp").agg(F.count("*").alias("_n"), F.min("_row_id").alias("_first"))
                .where("_n > 1").select("_fp", "_first")
            )
            df = keyed.join(F.broadcast(repeats), "_fp", "left").withColumn(
                flag, F.col("_first").isNotNull() & (F.col("_row_id") != F.col("_first"))
            ).drop("_first")
            if seen is not None:
                df = df.join(seen.select("_fp").distinct().withColumn("_old", F.lit(True)), "_fp", "left").withColumn(
                    flag, F.col(flag) | F.coalesce(F.col("_old"), F.lit(False))
                ).drop("_old")
            df = df.drop("_fp")
            fails[rule.id] = F.col(flag)
        elif rule.type == "reference":
            if rule.reference not in refs:
                raise ValueError(f"Reference {rule.reference} is not available for {rule.id}")
            ref = refs[rule.reference]
            renamed = ref.select(*[F.col(c).alias(f"{flag}{c}") for c in ref.columns]).withColumn(flag, F.lit(True))
            on = reduce(lambda a, b: a & b, [F.col(c) == F.col(f"{flag}_k{j}") for j, c in enumerate(rule.columns)])
            df = df.join(renamed, on, "left").drop(*[f"{flag}{c}" for c in ref.columns])
            fails[rule.id] = applicable(rule) & F.col(flag).isNull()

    def collect(severity):
        items = [F.when(cond, F.lit(r.id)) for r, cond in ((r, fails[r.id]) for r in ds.rules) if r.severity == severity]
        return F.array_compact(F.array(*items)) if items else F.array().cast("array<string>")

    return df.select(*columns, collect("error").alias("_errors"), collect("warning").alias("_warnings"))


def measure(annotated: DataFrame, ds: Dataset) -> dict:
    """Count checked and failed rows for every rule, plus row totals, in one pass."""
    aggs = [
        F.count("*").alias("rows"),
        F.sum((F.size("_errors") > 0).cast("long")).alias("bad"),
        F.sum(((F.size("_errors") == 0) & (F.size("_warnings") > 0)).cast("long")).alias("warned"),
    ]
    for i, r in enumerate(ds.rules):
        failed = F.array_contains("_errors" if r.severity == "error" else "_warnings", r.id)
        aggs += [F.sum(applicable(r).cast("long")).alias(f"a{i}"), F.sum(failed.cast("long")).alias(f"f{i}")]
    row = annotated.agg(*aggs).first()
    return {
        "rows": row["rows"], "quarantined": row["bad"] or 0, "warned": row["warned"] or 0,
        "rules": {r.id: {"checked": row[f"a{i}"] or 0, "failed": row[f"f{i}"] or 0} for i, r in enumerate(ds.rules)},
    }








































""""This file is our rule engine, the main part of the project. It checks every row of data with our rules.

First, it loads the trusted lists, like the official taxi zones. Then it gives each row a fingerprint, which helps us find duplicates.

The main function is annotate. It runs four types of checks. Not null checks that a value is not empty. Expression checks a condition, like the fare must be between 0 and 1000. Unique finds duplicate rows and keeps only the first copy. Reference checks that a value exists in the trusted list.

After checking, it adds two columns, errors and warnings, with the IDs of the failed rules. Rows with an error later go to quarantine, and rows with only a warning stay in the clean data.

At the end, the measure function counts how many rows were checked and how many failed for each rule. We use these counts for the quality score.

All of this runs on Spark in parallel, and the same file is used for both batch and streaming."""