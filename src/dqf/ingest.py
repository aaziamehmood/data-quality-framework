"""Reads raw files, checks their schema and writes typed bronze Parquet with source details."""
import shutil

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from .config import Dataset
from .settings import DATA, ROOT

# Raw types that convert to the expected type without losing information.
SAFE = {
    ("timestamp_ntz", "timestamp"), ("int", "bigint"), ("bigint", "int"), ("int", "double"), ("bigint", "double"),
    ("double", "bigint"), ("double", "int"), ("float", "double"),
}


def check_schema(actual: dict, ds: Dataset, is_text: bool) -> list:
    """Compare raw columns with the config. Text files carry no types, so only their columns are compared here."""
    lookup = {k.lower(): (k, v) for k, v in actual.items()}
    checks = []
    for c in ds.columns:
        found = lookup.pop(c["source"].lower(), None)
        if found is None:
            status, got = "missing", None
        else:
            got = found[1]
            if is_text:
                status = "ok"
            elif got == c["type"]:
                status = "ok"
            else:
                status = "converted" if (got, c["type"]) in SAFE else "type_mismatch"
        checks.append({"column_name": c["name"], "expected": c["type"], "actual": got, "status": status})
    for name, dtype in lookup.values():
        checks.append({"column_name": name, "expected": None, "actual": dtype, "status": "unexpected"})
    return checks


def conform(raw: DataFrame, ds: Dataset, checks: list) -> DataFrame:
    actual = {c.lower(): c for c in raw.columns}
    missing = {c["column_name"] for c in checks if c["status"] == "missing"}
    cols = []
    for c in ds.columns:
        value = F.lit(None) if c["name"] in missing else F.col(f"`{actual[c['source'].lower()]}`")
        cols.append(value.cast(c["type"]).alias(c["name"]))
    return raw.select(*cols, F.col("_source_file"))


def read_raw(spark: SparkSession, ds: Dataset, path) -> DataFrame:
    if ds.raw["format"] == "csv":
        raw = spark.read.option("header", True).option("quote", '"').option("escape", '"').option("multiLine", False).csv(path.as_posix())
    else:
        raw = spark.read.parquet(path.as_posix())
    return raw.withColumn("_source_file", F.lit(path.name))


def ingest(spark: SparkSession, ds: Dataset):
    """Returns (bronze DataFrame, schema checks, source file details)."""
    target = DATA / "bronze" / ds.name
    shutil.rmtree(target, ignore_errors=True)
    all_checks, sources = [], []
    for number, rel in enumerate(ds.files):
        path = ROOT / rel
        if not path.exists():
            raise FileNotFoundError(f"{rel} is missing. Run: run.bat setup")
        raw = read_raw(spark, ds, path)
        is_text = ds.raw["format"] == "csv"
        checks = check_schema({k: v for k, v in raw.dtypes if k != "_source_file"}, ds, is_text)
        if bad := [c["column_name"] for c in checks if c["status"] in ("missing", "type_mismatch")]:
            raise ValueError(f"Schema check failed for {path.name}: {bad}")
        # Row IDs stay unique across files: each file gets its own block of 10^12 IDs.
        typed = conform(raw, ds, checks).withColumn("_row_id", F.lit(number * 10**12) + F.monotonically_increasing_id())
        part = f"{target.as_posix()}/file={number}"
        typed.write.parquet(part)
        # A value that is present in the raw file but null after conversion could not be read as its type.
        names = {c["source"].lower(): c["name"] for c in ds.columns}
        raw_counts = raw.agg(*[F.count(f"`{c}`").alias(names[c.lower()]) for c in raw.columns if c.lower() in names]).first()
        typed_counts = spark.read.parquet(part).agg(F.count("*").alias("_rows"), *[F.count(c).alias(c) for c in ds.business_columns]).first()
        for c in checks:
            c["file"] = path.name
            if c["status"] != "unexpected":
                c["cast_failures"] = raw_counts[c["column_name"]] - typed_counts[c["column_name"]]
        all_checks += checks
        sources.append({"file": path.name, "bytes": path.stat().st_size, "rows": typed_counts["_rows"]})
    return spark.read.parquet(target.as_posix()).drop("file"), all_checks, sources












































"""his file brings the raw data into our system. This step is called ingestion.

First, Spark reads the raw file. The retail data is in CSV and the taxi data is in Parquet, and this file can read both.

Then it checks the schema. It compares the columns in the file with the columns written in our YAML file. If a column is missing, or its type cannot be converted safely, the pipeline stops there.

If everything is fine, it gives the columns our own clean names and converts them to the correct types. It also adds the source file name and a unique ID to every row, so we can trace each record.

Then it saves the data in Parquet format. We call this the Bronze layer. We do not remove any rows here. Bad rows are handled later by the rule engine.

At the end, it counts how many values could not be converted, so that problem is also recorded"""