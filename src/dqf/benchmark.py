"""Scalability test on one machine. Each thread count runs in its own process, so Spark starts fresh."""
import os
import shutil
import subprocess
import sys
import time

from .settings import DATA, ROOT, TMP, get_spark
from .store import connect, now, upsert

SIZES = [500_000, 1_000_000, 2_000_000, 4_000_000]
THREADS = [1, 2, 4]
REPEATS = 2
DATASET = "nyc_taxi"


def prepare(spark) -> None:
    bronze = spark.read.parquet((DATA / "bronze" / DATASET).as_posix())
    for n in SIZES:
        path = DATA / "benchmark" / f"rows_{n}"
        if not (path / "_SUCCESS").exists():
            # Eight files for every size, so each run can use all threads.
            bronze.limit(n).repartition(8).write.mode("overwrite").parquet(path.as_posix())


def worker(threads: int) -> None:
    """Time validate, split and write: the main work of the pipeline."""
    from .batch import split_write
    from .config import load_dataset
    from .engine import annotate, load_references

    spark = get_spark("dqf-benchmark", threads=threads)
    ds = load_dataset(DATASET)
    refs = load_references(spark, ds)
    out = TMP / f"benchmark_{threads}"

    def once(n):
        df = spark.read.parquet((DATA / "benchmark" / f"rows_{n}").as_posix())
        t = time.time()
        split_write(annotate(df, ds, refs), out)
        return time.time() - t

    once(SIZES[0])  # warm-up, not recorded
    for n in SIZES:
        for k in range(REPEATS):
            s = once(n)
            with connect() as con:
                upsert(con, "benchmarks", {"threads": threads, "rows": n, "repeat": k, "seconds": round(s, 2), "created_at": now()})
            print(f"  threads {threads} | rows {n:,} | run {k + 1} | {s:.1f} s | {n / s:,.0f} rows/s", flush=True)
    spark.stop()
    shutil.rmtree(out, ignore_errors=True)


def run_benchmark() -> None:
    spark = get_spark("dqf-benchmark-prepare")
    prepare(spark)
    spark.stop()
    with connect() as con:
        con.execute("DELETE FROM benchmarks")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    for t in THREADS:
        subprocess.run([sys.executable, "-W", "ignore", "-m", "dqf.benchmark", str(t)], check=True, env=env, cwd=ROOT)


if __name__ == "__main__":
    worker(int(sys.argv[1]))
















































"""this file tests scalability. It means we check how our system performs when the data grows, and when we add more threads.

We take four sizes: 500 thousand, 1 million, 2 million and 4 million rows. We run each size with 1, 2 and 4 threads, two times each. So there are 24 tests in total.

In each test, we measure the main work: checking the rules, splitting the rows, and writing the output. Each thread count starts a fresh Spark session, so the comparison is fair. We also do one warm-up run first, which is not counted.

The result is that 2 threads were the fastest, up to 1.71 times faster than one thread. Four threads did not help more, because this laptop has only 2 physical cores.

The times are saved in the database and shown on the Scalability page."""