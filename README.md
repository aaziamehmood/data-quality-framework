# Data Quality Framework

A data quality and governance framework for a big data pipeline. It checks real datasets with Apache Spark in batch and streaming mode, keeps rejected records in quarantine with the reasons, and shows the results in a dashboard.

**Course:** Big Data Analytics, Air University Islamabad
**Group:** Aazia Mehmood (231605), Waniah Maryam (231629)
**Instructor:** Sir Junaid Yousaf

## Quick start

Open this folder in VS Code, open a terminal (Ctrl + `) and run:

```powershell
.\run.bat dashboard
```

The dashboard opens at http://localhost:8000. The saved results are included, so nothing needs to be processed first. Press Ctrl+C in the terminal to stop it.

On a new computer, run `.\run.bat setup` first. It needs Windows, Python 3.13, Java 21 and an internet connection. It downloads about 240 MB of data, plus the Python packages.

## Commands

| Command | What it does |
|---|---|
| `.\run.bat dashboard` | Opens the dashboard |
| `.\run.bat setup` | Installs packages and downloads the data |
| `.\run.bat batch` | Runs both batch pipelines |
| `.\run.bat stream` | Runs the streaming pipeline |
| `.\run.bat stream --resume` | Continues a stopped stream |
| `.\run.bat accuracy` | Measures how well known errors are detected |
| `.\run.bat benchmark` | Runs the scalability test. Close other programs first |
| `.\run.bat test` | Runs the automated tests |
| `.\run.bat report` | Rebuilds the Word report from the saved results |

To see live streaming, keep the dashboard open on the Live streaming page and run `.\run.bat stream` in a second terminal.

## Folders

| Folder | Content |
|---|---|
| `config/` | Dataset definitions, quality rules and score weights (YAML) |
| `src/dqf/` | The framework: ingest, profiling, rule engine, batch, streaming, governance |
| `api/` | FastAPI backend, read-only |
| `web/` | React dashboard, with the built version in `web/dist` |
| `tests/` | Automated tests |
| `results/` | Saved metrics, lineage and metadata (SQLite) |
| `docs/` | Word report, links, figures and screenshots |
| `data/` | Raw and processed data, created by `setup` and `batch` |

## Changing a rule

Edit `config/nyc_taxi.yaml` or `config/online_retail.yaml`, then run the batch pipeline again. Set `severity` to `error` to quarantine failing records, or to `warning` to only flag them.

## If something fails

- **Port 8000 is in use:** a dashboard is already running. Close its terminal and try again.
- **Out of memory:** close other programs. The pipeline uses up to 2 GB.
- **Very slow or failing runs:** check that C: has free space, because Windows uses it when memory is full.




#query
"""
.\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('results/dqf.sqlite'); [print(r) for r in c.execute('select dataset, mode, status, rows_in, rows_clean, rows_quarantined from runs')]"

"""