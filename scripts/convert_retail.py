"""Converts the retail workbook to one CSV per sheet, so Spark can read it. Values are not cleaned or changed."""
import csv
import sys
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

RAW = Path(__file__).resolve().parents[1] / "data" / "raw" / "retail"
SHEETS = {"Year 2009-2010": "online_retail_2009_2010.csv", "Year 2010-2011": "online_retail_2010_2011.csv"}


def text(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).replace("\r", " ").replace("\n", " ")


def main(path: Path) -> None:
    book = load_workbook(path, read_only=True)
    for sheet, name in SHEETS.items():
        rows = 0
        with open(RAW / name, "w", newline="", encoding="utf-8") as f:
            out = csv.writer(f)
            for row in book[sheet].iter_rows(values_only=True):
                out.writerow([text(v) for v in row])
                rows += 1
        print(f"{name}: {rows - 1:,} rows", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RAW / "online_retail_II.xlsx")
