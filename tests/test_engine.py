from datetime import datetime

import pytest

from dqf.config import dataset_names, load_dataset, load_framework, parse_dataset
from dqf.engine import annotate, load_references, measure
from dqf.ingest import check_schema
from dqf.scoring import dimension_scores, overall_score

GOOD = dict(
    vendor_id=1, pickup_at=datetime(2025, 1, 5, 10), dropoff_at=datetime(2025, 1, 5, 10, 15), passenger_count=1,
    trip_distance=2.5, rate_code_id=1, store_and_fwd_flag="N", pu_location_id=100, do_location_id=161, payment_type=1,
    fare_amount=12.0, extra=0.0, mta_tax=0.5, tip_amount=2.0, tolls_amount=0.0, improvement_surcharge=1.0,
    total_amount=18.0, congestion_surcharge=2.5, airport_fee=0.0, cbd_congestion_fee=0.75,
)


@pytest.fixture(scope="module")
def taxi():
    return load_dataset("nyc_taxi")


def check(spark, taxi, rows, seen=None):
    schema = ", ".join(f"{c['name']} {c['type']}" for c in taxi.columns) + ", _source_file string, _row_id bigint"
    names = taxi.business_columns
    data = [tuple({**GOOD, **r}[n] for n in names) + ("yellow_tripdata_2025-01.parquet", i) for i, r in enumerate(rows)]
    df = annotate(spark.createDataFrame(data, schema), taxi, load_references(spark, taxi), seen)
    return df, {r["_row_id"]: (set(r["_errors"]), set(r["_warnings"])) for r in df.collect()}


def test_configs_load():
    assert dataset_names() == ["nyc_taxi", "online_retail"]
    for n in dataset_names():
        assert {r.dimension for r in load_dataset(n).rules} == set(load_framework()["weights"])


def test_bad_config_is_rejected():
    with pytest.raises(ValueError):
        parse_dataset("name: x\nfiles: []\ncolumns: [{name: a, source: a, type: int}]\n"
                      "rules: [{id: R1, type: not_null, dimension: completeness, severity: error, columns: [b], description: d}]")


def test_each_rule_type(spark, taxi):
    df, got = check(spark, taxi, [
        {},                                                        # 0 clean
        {"fare_amount": -5.0},                                     # 1 range
        {"pickup_at": None},                                       # 2 missing
        {"pu_location_id": 999},                                   # 3 reference
        {"dropoff_at": datetime(2025, 1, 5, 9)},                   # 4 order
        {"passenger_count": None},                                 # 5 warning only
        {"pickup_at": datetime(2024, 12, 31, 10), "dropoff_at": datetime(2024, 12, 31, 10, 9)},  # 6 wrong month
        {"trip_distance": 150.0},                                  # 7 impossible speed
        {},                                                        # 8 duplicate of 0
        {"fare_amount": -5.0, "pu_location_id": 999},              # 9 two failures
    ])
    assert got[0] == (set(), set())
    assert got[1][0] == {"TX_V02"}
    assert got[2][0] == {"TX_C01"}
    assert got[3][0] == {"TX_R01"}
    assert got[4][0] == {"TX_S01"}
    assert got[5] == (set(), {"TX_C05"})
    assert got[6][0] == {"TX_S03"}
    assert got[7][0] == {"TX_S04"}
    assert got[8][0] == {"TX_U01"}
    assert got[9][0] == {"TX_V02", "TX_R01"}
    m = measure(df, taxi)
    assert (m["rows"], m["quarantined"], m["warned"]) == (10, 8, 1)
    assert m["rules"]["TX_U01"] == {"checked": 10, "failed": 1}
    assert m["rules"]["TX_V04"]["checked"] == 9  # the null is left to the completeness rule


def test_null_position_is_not_a_duplicate(spark, taxi):
    _, got = check(spark, taxi, [
        {"passenger_count": None, "payment_type": 1}, {"passenger_count": 1, "payment_type": None},
    ])
    assert all("TX_U01" not in e for e, _ in got.values())


def test_duplicate_of_earlier_batch(spark, taxi):
    from dqf.engine import fingerprint

    rule = next(r for r in taxi.rules if r.type == "unique")
    first, _ = check(spark, taxi, [{}])
    seen = first.select(fingerprint(rule.columns).alias("_fp"))
    _, got = check(spark, taxi, [{}, {"fare_amount": 13.0}], seen)
    assert got[0][0] == {"TX_U01"} and got[1][0] == set()


def test_schema_check(taxi):
    actual = {c["source"]: c["type"] for c in taxi.columns}
    del actual["fare_amount"]
    actual["tpep_pickup_datetime"], actual["VendorID"], actual["new_col"] = "timestamp_ntz", "string", "int"
    status = {c["column_name"]: c["status"] for c in check_schema(actual, taxi, False)}
    assert status["fare_amount"] == "missing" and status["pickup_at"] == "converted"
    assert status["vendor_id"] == "type_mismatch" and status["new_col"] == "unexpected" and status["extra"] == "ok"


def test_scoring(taxi):
    results = {r.id: {"checked": 0, "failed": 0} for r in taxi.rules}
    results["TX_C01"], results["TX_V01"] = {"checked": 100, "failed": 10}, {"checked": 100, "failed": 30}
    dims = dimension_scores(taxi.rules, results)
    assert dims["completeness"]["score"] == 90 and dims["validity"]["score"] == 70 and len(dims) == 2
    assert overall_score(dims, load_framework()["weights"]) == pytest.approx(80)
