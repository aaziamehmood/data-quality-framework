"""Downloads the public datasets and the Hadoop files Spark needs on Windows. Files that exist are skipped."""
import subprocess
import sys
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAXI = "https://d37ci6vzurychx.cloudfront.net"
WINUTILS = "https://raw.githubusercontent.com/kontext-tech/winutils/master/hadoop-3.4.0-win10-x64/bin"
WORKBOOK = "data/raw/retail/online_retail_II.xlsx"
FILES = {
    **{f"data/raw/taxi/yellow_tripdata_2025-{m}.parquet": f"{TAXI}/trip-data/yellow_tripdata_2025-{m}.parquet" for m in ("01", "02", "03")},
    "data/raw/reference/taxi_zone_lookup.csv": f"{TAXI}/misc/taxi_zone_lookup.csv",
    # Same bytes as the workbook inside the official UCI download, which is very slow. Checked below.
    WORKBOOK: "https://huggingface.co/datasets/michaelmallari/online-retail-ii/resolve/main/online-retail-ii.xlsx",
    "tools/hadoop/bin/winutils.exe": f"{WINUTILS}/winutils.exe",
    "tools/hadoop/bin/hadoop.dll": f"{WINUTILS}/hadoop.dll",
}
UCI_CRC32 = 0xE51262E5


def main() -> None:
    for rel, url in FILES.items():
        path = ROOT / rel
        if path.exists():
            print(f"exists      {rel}")
            continue
        print(f"downloading {rel}", flush=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        urllib.request.urlretrieve(url, part)
        part.replace(path)
    if zlib.crc32((ROOT / WORKBOOK).read_bytes()) != UCI_CRC32:
        sys.exit("The retail workbook does not match the official UCI file. Delete it and try again.")
    if not all((ROOT / f"data/raw/retail/online_retail_{y}.csv").exists() for y in ("2009_2010", "2010_2011")):
        print("converting the retail workbook, this takes a few minutes", flush=True)
        subprocess.run([sys.executable, str(ROOT / "scripts" / "convert_retail.py")], check=True)
    print("Data is ready.")


if __name__ == "__main__":
    main()
