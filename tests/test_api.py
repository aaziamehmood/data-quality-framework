"""Checks the API against the saved results. Skipped when no pipeline has run yet."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if not (ROOT / "results" / "dqf.sqlite").exists():
    pytest.skip("no saved results", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from api.main import app  # noqa: E402

client = TestClient(app)


@pytest.mark.parametrize("name", ["nyc_taxi", "online_retail"])
def test_dataset_pages(name):
    run = client.get(f"/api/datasets/{name}/compare").json()["run"]
    assert run["rows_in"] == run["rows_clean"] + run["rows_quarantined"]
    assert run["score_after"] >= run["score_before"]
    rules = client.get(f"/api/datasets/{name}/rules").json()["rules"]
    assert rules and all(r["failed_after"] == 0 for r in rules if r["severity"] == "error")
    assert client.get(f"/api/datasets/{name}/profile").json()["columns"]
    graph = client.get(f"/api/datasets/{name}/lineage").json()["graph"]
    rows = {n["id"]: n["rows"] for n in graph["nodes"]}
    assert rows["clean"] + rows["quarantine"] == rows["bronze"] == run["rows_in"]


def test_quarantine_filter_and_export():
    page = client.get("/api/datasets/online_retail/quarantine", params={"rule": "RT_C04", "size": 100}).json()
    assert page["matching"] > 0 and all("RT_C04" in r["rules"] for r in page["rows"])
    csv = client.get("/api/datasets/online_retail/quarantine.csv", params={"rule": "RT_C04"}).text
    assert csv.startswith("failed_rules,invoice") and len(csv.splitlines()) == page["matching"] + 1


def test_other_pages_and_errors():
    assert client.get("/api/overview").json()["datasets"]
    assert len(client.get("/api/catalog").json()) == 2
    stream = client.get("/api/stream").json()
    if stream["run"]:
        assert sum(b["rows_in"] for b in stream["batches"]) == stream["run"]["rows_in"]
    assert client.get("/api/datasets/unknown/compare").status_code == 404
    assert client.get("/api/unknown").status_code == 404
