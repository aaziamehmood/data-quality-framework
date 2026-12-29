"""Column profiling. Counts and statistics use every row; histograms and top values use a labelled sample."""
from collections import Counter
from datetime import datetime

import numpy as np
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

NUMERIC = ("int", "bigint", "double", "float", "smallint")


def profile(df: DataFrame, columns: list, sample_rows: int) -> list:
    types = dict(df.dtypes)
    aggs = [F.count("*").alias("n")]
    for i, c in enumerate(columns):
        aggs += [
            F.count(c).alias(f"c{i}"), F.approx_count_distinct(c, 0.03).alias(f"d{i}"),
            F.min(c).cast("string").alias(f"min{i}"), F.max(c).cast("string").alias(f"max{i}"),
        ]
        if types[c] in NUMERIC:
            aggs += [
                F.avg(c).alias(f"avg{i}"), F.stddev(c).alias(f"sd{i}"),
                F.percentile_approx(c, [0.01, 0.25, 0.5, 0.75, 0.99], 1000).alias(f"q{i}"),
            ]
    row = df.agg(*aggs).first()
    n = row["n"]
    fraction = min(1.0, sample_rows / n) if n else 1.0
    sample = df.select(*columns).sample(False, fraction, seed=7).collect()

    out = []
    for i, c in enumerate(columns):
        nulls = n - row[f"c{i}"]
        distinct = min(row[f"d{i}"], row[f"c{i}"])
        stats = {
            "type": types[c], "rows": n, "nulls": nulls, "null_pct": 100.0 * nulls / n if n else 0.0,
            "distinct_approx": distinct, "min": row[f"min{i}"], "max": row[f"max{i}"], "sample_rows": len(sample),
        }
        values = [r[c] for r in sample if r[c] is not None]
        if types[c] in NUMERIC and row[f"q{i}"]:
            q = row[f"q{i}"]
            stats.update(mean=row[f"avg{i}"], stddev=row[f"sd{i}"], p01=q[0], p25=q[1], median=q[2], p75=q[3], p99=q[4])
            if values and distinct > 12 and q[4] > q[0]:
                counts, edges = np.histogram([v for v in values if q[0] <= v <= q[4]], bins=20, range=(q[0], q[4]))
                stats["histogram"] = {"counts": counts.tolist(), "edges": [round(float(e), 4) for e in edges]}
        elif types[c].startswith("timestamp") and values:
            days = Counter(v.date().isoformat() if isinstance(v, datetime) else str(v) for v in values)
            top_days = sorted(d for d, _ in days.most_common(400))
            stats["timeline"] = {"days": top_days, "counts": [days[d] for d in top_days]}
        if "histogram" not in stats and "timeline" not in stats and values:
            stats["top"] = [
                {"value": str(v), "count": k, "pct": 100.0 * k / len(values)} for v, k in Counter(values).most_common(10)
            ]
        out.append({"column_name": c, "position": i, "stats": stats})
    return out






































"""rofiling means understanding the data before we clean it.

It goes through every column. First, it finds how many values are missing, how many are distinct, and the minimum and maximum. For number columns, it also calculates the average, standard deviation and percentiles.

This helps us see problems. For example, in the taxi data the minimum fare is minus 1,807 dollars, which is clearly wrong.

All these statistics use every row, and Spark calculates them in one pass. For the charts, we use a random sample of about 100,000 rows, because bringing millions of rows to Python would be slow.

We run this file twice, before and after cleaning, so the dashboard can show the difference"""