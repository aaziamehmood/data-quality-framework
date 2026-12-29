"""Paths and Spark session setup. Everything heavy stays inside the project folder."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config"
DATA = ROOT / "data"
RAW = DATA / "raw"
RESULTS = ROOT / "results"
DB_PATH = RESULTS / "dqf.sqlite"
TMP = ROOT / ".cache" / "tmp"
HADOOP = ROOT / "tools" / "hadoop"


def prepare_env() -> None:
    TMP.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = os.environ["TMP"] = str(TMP)
    os.environ["SPARK_LOCAL_DIRS"] = str(TMP / "spark")
    os.environ["PYSPARK_PYTHON"] = os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable
    os.environ.pop("SPARK_HOME", None)
    if os.name == "nt":
        os.environ["HADOOP_HOME"] = str(HADOOP)
        hbin = str(HADOOP / "bin")
        if hbin not in os.environ["PATH"]:
            os.environ["PATH"] = hbin + os.pathsep + os.environ["PATH"]


def get_spark(app: str = "dqf", threads: int | str = "*", memory: str | None = None, shuffle: int = 8):
    """Local Spark session sized for a small machine."""
    prepare_env()
    from pyspark.sql import SparkSession

    memory = memory or os.environ.get("DQF_DRIVER_MEMORY", "2g")
    java_opts = f"-Djava.io.tmpdir={TMP.as_posix()}"
    spark = (
        SparkSession.builder.appName(app)
        .master(f"local[{threads}]")
        .config("spark.driver.memory", memory)
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.driver.extraJavaOptions", java_opts)
        .config("spark.sql.shuffle.partitions", str(shuffle))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.ansi.enabled", "false")
        .config("spark.sql.warehouse.dir", (TMP / "warehouse").as_uri())
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark
