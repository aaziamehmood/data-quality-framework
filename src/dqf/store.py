"""SQLite store for metadata, lineage and metrics. The dashboard reads only from here."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .settings import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, dataset TEXT, mode TEXT, status TEXT, started_at TEXT,
  finished_at TEXT, duration_s REAL, rows_in INT, rows_clean INT, rows_quarantined INT, rows_warned INT,
  score_before REAL, score_after REAL, rules_version TEXT, spark_version TEXT, info TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS rules(dataset TEXT, version TEXT, rule_id TEXT, type TEXT, dimension TEXT, severity TEXT,
  columns TEXT, description TEXT, definition TEXT, PRIMARY KEY(dataset, version, rule_id));
CREATE TABLE IF NOT EXISTS rule_results(run_id TEXT, phase TEXT, rule_id TEXT, checked INT, failed INT,
  PRIMARY KEY(run_id, phase, rule_id));
CREATE TABLE IF NOT EXISTS dimension_scores(run_id TEXT, phase TEXT, dimension TEXT, checked INT, failed INT, score REAL,
  PRIMARY KEY(run_id, phase, dimension));
CREATE TABLE IF NOT EXISTS profiles(run_id TEXT, phase TEXT, column_name TEXT, position INT, stats TEXT,
  PRIMARY KEY(run_id, phase, column_name));
CREATE TABLE IF NOT EXISTS schema_checks(run_id TEXT, file TEXT, column_name TEXT, expected TEXT, actual TEXT,
  status TEXT, cast_failures INT);
CREATE TABLE IF NOT EXISTS lineage(run_id TEXT PRIMARY KEY, graph TEXT);
CREATE TABLE IF NOT EXISTS datasets(name TEXT PRIMARY KEY, info TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS quarantine_samples(run_id TEXT, row_id INT, rules TEXT, record TEXT,
  PRIMARY KEY(run_id, row_id));
CREATE TABLE IF NOT EXISTS stream_batches(run_id TEXT, batch_id INT, finished_at TEXT, rows_in INT, rows_clean INT,
  rows_quarantined INT, rows_warned INT, score REAL, duration_s REAL, failures TEXT, PRIMARY KEY(run_id, batch_id));
CREATE TABLE IF NOT EXISTS accuracy(dataset TEXT, error_type TEXT, rule_id TEXT, detectable INT, injected INT, caught INT,
  false_alarms INT, controls INT, created_at TEXT, PRIMARY KEY(dataset, error_type));
CREATE TABLE IF NOT EXISTS benchmarks(threads INT, rows INT, repeat INT, seconds REAL, created_at TEXT,
  PRIMARY KEY(threads, rows, repeat));
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect(path=None):
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def upsert(con, table: str, row: dict) -> None:
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    values = [json.dumps(v, default=str) if isinstance(v, (dict, list)) else v for v in row.values()]
    con.execute(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({marks})", values)


def save_measure(con, run_id: str, phase: str, results: dict, dims: dict) -> None:
    for rid, r in results.items():
        upsert(con, "rule_results", {"run_id": run_id, "phase": phase, "rule_id": rid, **r})
    for d, r in dims.items():
        upsert(con, "dimension_scores", {"run_id": run_id, "phase": phase, "dimension": d, **r})












































"""his file manages our database. We use SQLite, and the file is dqf.sqlite in the results folder.

First, it defines 12 tables, for things like runs, rules, scores, lineage and streaming batches.

The connect function opens the database, saves the changes and closes it safely. If there is an error in the middle, the changes are not saved, so we do not get half-written results.

The upsert function adds a new row, or replaces it if it already exists. So if the same batch is saved again, we do not get duplicates.

The save_measure function stores the rule results and the scores.

The pipelines write their results here, and the dashboard reads them through the API."""