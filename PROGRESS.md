# Progress

**Current state:** all phases are done. The project is ready to submit.

| Phase | Status | Evidence |
|---|---|---|
| Environment | Done | Spark 4.3.0 runs batch and streaming on Windows with the Hadoop 3.4.0 files |
| Core engine and batch | Done | Taxi: 7,052,769 in, 496,700 quarantined. Retail: 1,067,371 in, 270,209 quarantined |
| Streaming | Done | 480,000 records in 12 batches. Stop and resume tested |
| Accuracy test | Done | 14,401 of 14,401 covered errors caught, 0 of 4,689 outside the rules |
| Dashboard | Done | 9 pages checked in the browser, light, dark and phone width |
| Scalability | Done | 24 timed runs, 0.5M to 4M rows, 1, 2 and 4 threads |
| Report | Done | `docs/Project_Report.docx`, built by `run.bat report` |
| Tests | Done | 11 tests pass |

## Changes from the plan
- The retail workbook comes from a Hugging Face copy, because the UCI site was too slow. Size and CRC-32 match the official file.
- PyArrow is not used. Windows Application Control blocks it on this computer, so Spark prepares the stream files.
- The largest scalability test has 4 million rows, not 6 million.

## Known limits
- The Word report was not opened in Word, because Word is not installed on this computer.
- `run.bat setup` was not tested on a different computer.
- Scalability runs vary between repeats, by up to about 57 percent in the worst case.

## Possible next steps
Anomaly detection, a Kafka source, a cluster test, and a way to correct quarantined records.
