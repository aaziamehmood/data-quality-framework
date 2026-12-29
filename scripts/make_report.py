"""Builds docs/Project_Report.docx. Every result is read from the saved results, so rerunning updates the numbers."""
import json
import sqlite3
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
FIG, SHOTS = ROOT / "docs" / "figures", ROOT / "docs" / "screenshots"
FIG.mkdir(parents=True, exist_ok=True)
BLUE, ORANGE, AQUA, INK, GREY = "#257de0", "#f47230", "#00b894", "#17202b", "#5d6978"
ORDER = ["completeness", "validity", "consistency", "uniqueness", "referential"]
NAMES = {"nyc_taxi": "NYC Yellow Taxi", "online_retail": "UCI Online Retail II"}
plt.rcParams.update({"font.family": "Segoe UI", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#c9d1da", "text.color": INK, "axes.labelcolor": GREY, "xtick.color": GREY, "ytick.color": INK})

con = sqlite3.connect(ROOT / "results" / "dqf.sqlite")
con.row_factory = sqlite3.Row


def q(sql, *args):
    return [dict(r) for r in con.execute(sql, args)]


def n(v):
    return f"{v:,.0f}"


def p(v, d=2):
    return f"{v:.{d}f}%"


RUN = {d: q("SELECT * FROM runs WHERE dataset=? AND mode='batch' AND status='success' ORDER BY started_at DESC LIMIT 1", d)[0] for d in NAMES}
DIMS = {d: {(x["phase"], x["dimension"]): x for x in q("SELECT * FROM dimension_scores WHERE run_id=?", RUN[d]["run_id"])} for d in NAMES}
RULES = {d: q("""SELECT u.*, b.checked, b.failed, a.failed AS failed_after FROM rules u
    JOIN rule_results b ON b.rule_id=u.rule_id AND b.run_id=? AND b.phase='before'
    JOIN rule_results a ON a.rule_id=u.rule_id AND a.run_id=? AND a.phase='after'
    WHERE u.dataset=? AND u.version=? ORDER BY u.rule_id""", RUN[d]["run_id"], RUN[d]["run_id"], d, RUN[d]["rules_version"]) for d in NAMES}
FAILED = {r["rule_id"]: r["failed"] for d in NAMES for r in RULES[d]}
STREAM = q("SELECT * FROM runs WHERE mode='stream' AND status='success' ORDER BY started_at DESC LIMIT 1")[0]
BATCHES = q("SELECT * FROM stream_batches WHERE run_id=? ORDER BY batch_id", STREAM["run_id"])
ACC = q("SELECT * FROM accuracy ORDER BY dataset, detectable DESC, error_type")
BENCH = {}
for r in q("SELECT * FROM benchmarks"):
    BENCH.setdefault((r["rows"], r["threads"]), []).append(r["seconds"])
MEAN = {k: statistics.mean(v) for k, v in BENCH.items()}
SIZES, THREADS = sorted({k[0] for k in MEAN}), sorted({k[1] for k in MEAN})
INFO = {d: json.loads(RUN[d]["info"]) for d in NAMES}

# ---------------------------------------------------------------- figures


def save(fig, name):
    fig.tight_layout()
    fig.savefig(FIG / name, dpi=200)
    plt.close(fig)
    return FIG / name


def architecture():
    fig, ax = plt.subplots(figsize=(7.4, 3.5))
    ax.set_xlim(0, 100), ax.set_ylim(0, 50), ax.axis("off")

    def box(x, y, w, text, color):
        ax.add_patch(plt.Rectangle((x, y), w, 9, facecolor="white", edgecolor=color, linewidth=1.6))
        ax.text(x + w / 2, y + 4.5, text, ha="center", va="center", fontsize=8.3)

    def arrow(a, b, dashed=False):
        ax.annotate("", b, a, arrowprops={"arrowstyle": "-|>", "color": GREY, "lw": 1.2, "ls": "--" if dashed else "-"})

    box(0, 36, 17, "Raw files\n(batch)", ORANGE), box(0, 8, 17, "Small files\n(streaming)", ORANGE)
    box(23, 36, 17, "Ingest and\nschema check", BLUE), box(23, 8, 17, "Structured\nStreaming", BLUE)
    box(46, 22, 17, "Rule engine\n(Spark)", BLUE), box(46, 39, 17, "YAML rules and\nreference data", AQUA)
    box(69, 36, 14, "Clean data\n(Parquet)", AQUA), box(69, 8, 14, "Quarantine\n(Parquet)", "#dc3c3d")
    box(69, 22, 14, "Metadata\n(SQLite)", AQUA), box(88, 22, 12, "API and\ndashboard", BLUE)
    arrow((17, 40.5), (23, 40.5)), arrow((17, 12.5), (23, 12.5)), arrow((40, 40.5), (47, 31)), arrow((40, 12.5), (47, 22))
    arrow((54.5, 39), (54.5, 31), True), arrow((63, 29), (69, 38)), arrow((63, 24), (69, 15)), arrow((63, 26.5), (69, 26.5)), arrow((83, 26.5), (88, 26.5))
    return save(fig, "architecture.png")


def before_after():
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.1), sharey=True)
    for ax, d in zip(axes, NAMES):
        for i, (phase, color) in enumerate((("before", ORANGE), ("after", BLUE))):
            ax.bar([k + (i - 0.5) * 0.36 for k in range(5)], [DIMS[d][(phase, x)]["score"] for x in ORDER], 0.33, color=color, label=phase.capitalize())
        ax.set_xticks(range(5), [x[:12].capitalize() for x in ORDER], rotation=25, ha="right")
        ax.set_title(NAMES[d], fontsize=10.5, loc="left")
        ax.grid(axis="y", color="#e3e8ee"), ax.set_axisbelow(True)
    low = min(x["score"] for d in NAMES for x in DIMS[d].values())
    axes[0].set_ylim(int(low // 5 * 5), 100.4), axes[0].set_ylabel("Checks passed (%)")
    axes[1].legend(frameon=False, ncol=2, loc="lower right", bbox_to_anchor=(1, 1.1))
    return save(fig, "before_after.png")


def violations():
    fig, axes = plt.subplots(2, 1, figsize=(7.4, 5.2))
    for ax, d in zip(axes, NAMES):
        top = sorted((r for r in RULES[d] if r["failed"]), key=lambda r: -r["failed"])[:6][::-1]
        bars = ax.barh([r["description"] for r in top], [r["failed"] for r in top], color=BLUE, height=0.6)
        ax.bar_label(bars, [n(r["failed"]) for r in top], padding=4, fontsize=9)
        ax.set_title(NAMES[d], fontsize=10.5, loc="left"), ax.margins(x=0.14)
        ax.xaxis.set_major_formatter(lambda v, _: f"{v / 1000:,.0f}K"), ax.tick_params(axis="y", labelsize=8.5, length=0)
    return save(fig, "violations.png")


def stream_chart():
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 2.8))
    x = [b["batch_id"] for b in BATCHES]
    axes[0].plot(x, [b["score"] for b in BATCHES], color=BLUE, marker="o", markersize=5, lw=2), axes[0].set_ylabel("Quality score")
    axes[1].plot(x, [b["duration_s"] for b in BATCHES], color=BLUE, marker="o", markersize=5, lw=2), axes[1].set_ylabel("Processing seconds"), axes[1].set_ylim(0)
    for ax in axes:
        ax.set_xlabel("Micro-batch"), ax.grid(axis="y", color="#e3e8ee"), ax.set_xticks(x)
    return save(fig, "streaming.png")


def scaling():
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3))
    for t, c in zip(THREADS, (BLUE, ORANGE, AQUA)):
        axes[0].plot([s / 1e6 for s in SIZES], [MEAN[(s, t)] for s in SIZES], color=c, marker="o", markersize=5, lw=2, label=f"{t} thread{'s' if t > 1 else ''}")
    axes[0].set_xlabel("Rows (millions)"), axes[0].set_ylabel("Mean seconds"), axes[0].legend(frameon=False), axes[0].set_ylim(0)
    for i, (t, c) in enumerate(zip(THREADS, (BLUE, ORANGE, AQUA))):
        axes[1].bar([k + (i - 1) * 0.27 for k in range(len(SIZES))], [MEAN[(s, 1)] / MEAN[(s, t)] for s in SIZES], 0.25, color=c)
    axes[1].set_xticks(range(len(SIZES)), [f"{s / 1e6:g}M" for s in SIZES]), axes[1].set_xlabel("Rows"), axes[1].set_ylabel("Speedup over 1 thread")
    for ax in axes:
        ax.grid(axis="y", color="#e3e8ee"), ax.set_axisbelow(True)
    return save(fig, "scalability.png")


# ---------------------------------------------------------------- document helpers
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(2.3)
sec.top_margin = sec.bottom_margin = Cm(2.2)
base = doc.styles["Normal"]
base.font.name, base.font.size = "Calibri", Pt(11)
base.paragraph_format.space_after, base.paragraph_format.line_spacing = Pt(7), 1.12
for level, size in ((1, 17), (2, 13)):
    s = doc.styles[f"Heading {level}"]
    s.font.name, s.font.size, s.font.bold, s.font.color.rgb = "Calibri", Pt(size), True, RGBColor(0x17, 0x57, 0xAC)
    s.element.rPr.rFonts.set(qn("w:asciiTheme"), "minorHAnsi")
    s.element.rPr.rFonts.set(qn("w:hAnsiTheme"), "minorHAnsi")
    s.paragraph_format.space_before, s.paragraph_format.space_after = Pt(18 if level == 1 else 12), Pt(6)
counts = {"Figure": 0, "Table": 0}


def field(par, code):
    for kind, text in (("begin", None), (None, code), ("separate", None), ("t", "Right-click and choose Update Field"), ("end", None)):
        run = par.add_run()
        if kind in ("begin", "separate", "end"):
            e = OxmlElement("w:fldChar")
            e.set(qn("w:fldCharType"), kind)
        elif kind == "t":
            run.text = text if code.startswith("TOC") else "1"
            continue
        else:
            e = OxmlElement("w:instrText")
            e.set(qn("xml:space"), "preserve")
            e.text = text
        run._r.append(e)


def h(text, level=1):
    doc.add_heading(text, level)


def t(text):
    return doc.add_paragraph(text)


def bullets(items, style="List Bullet"):
    for i in items:
        par = doc.add_paragraph(style=style)
        par.paragraph_format.space_after = Pt(3)
        if isinstance(i, tuple):
            par.add_run(i[0] + ": ").bold = True
            i = i[1]
        par.add_run(i)


def caption(kind, text):
    counts[kind] += 1
    par = doc.add_paragraph()
    par.alignment = WD_ALIGN_PARAGRAPH.CENTER if kind == "Figure" else WD_ALIGN_PARAGRAPH.LEFT
    par.paragraph_format.keep_with_next = kind == "Table"
    run = par.add_run(f"{kind} {counts[kind]}. {text}")
    run.font.size, run.italic = Pt(9.5), True


def figure(path, text, width=16.2):
    if not Path(path).exists():
        raise FileNotFoundError(f"{path} is missing")
    doc.add_picture(str(path), width=Cm(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.paragraphs[-1].paragraph_format.keep_with_next = True
    caption("Figure", text)


def table(text, head, rows, widths, num=()):
    caption("Table", text)
    tb = doc.add_table(rows=1, cols=len(head))
    tb.style, tb.alignment, tb.autofit = "Light Grid Accent 1", WD_TABLE_ALIGNMENT.CENTER, False
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    tb.rows[0]._tr.get_or_add_trPr().append(repeat)
    for r, values in enumerate([head, *rows]):
        cells = tb.rows[0].cells if r == 0 else tb.add_row().cells
        for i, v in enumerate(values):
            cells[i].width = Cm(widths[i])
            par = cells[i].paragraphs[0]
            par.paragraph_format.space_after = Pt(1)
            run = par.add_run(str(v))
            run.font.size, run.bold = Pt(9), r == 0
            if i in num:
                par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


# ---------------------------------------------------------------- title page
for text, size, bold, gap in (("Air University Islamabad", 16, True, 70), ("Big Data Analytics", 13, False, 4), ("Project Report", 13, False, 80),
                              ("Data Quality Framework", 28, True, 10), ("A Data Quality and Governance Framework for a Big Data Pipeline", 14, False, 6)):
    par = doc.add_paragraph()
    par.alignment, par.paragraph_format.space_before = WD_ALIGN_PARAGRAPH.CENTER, Pt(gap)
    run = par.add_run(text)
    run.font.size, run.bold = Pt(size), bold
for label, lines in (("Submitted by", ["Aazia Mehmood (231605)", "Waniah Maryam (231629)"]), ("Submitted to", ["Sir Junaid Yousaf"]), ("Date", ["21 December 2026"])):
    par = doc.add_paragraph()
    par.alignment, par.paragraph_format.space_before = WD_ALIGN_PARAGRAPH.CENTER, Pt(38)
    par.add_run(label).bold = True
    for line in lines:
        par.add_run("\n" + line).font.size = Pt(12.5)
doc.add_page_break()
par = doc.add_paragraph()
run = par.add_run("Contents")
run.bold, run.font.size = True, Pt(17)
toc_par = doc.add_paragraph()
doc.add_page_break()
foot = sec.footer.paragraphs[0]
foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
field(foot, "PAGE")
sec.different_first_page_header_footer = True

taxi, retail = RUN["nyc_taxi"], RUN["online_retail"]
total_in = taxi["rows_in"] + retail["rows_in"]
total_bad = taxi["rows_quarantined"] + retail["rows_quarantined"]
best = max(MEAN, key=lambda k: k[0] / MEAN[k])
speed = {k: MEAN[(k[0], 1)] / v for k, v in MEAN.items()}
detect = [a for a in ACC if a["detectable"]]
hidden = [a for a in ACC if not a["detectable"]]
caught, injected = sum(a["caught"] for a in detect), sum(a["injected"] for a in detect)
top_t = max(THREADS)

h("Abstract")
t(f"Big data pipelines often pass on incomplete, invalid or repeated records without anyone noticing. This project builds a framework that finds such records, explains why each one failed, and keeps them away from clean data. It uses Apache Spark for batch and streaming processing and was tested on two real datasets with {n(total_in)} records in total. "
  f"The framework quarantined {n(total_bad)} records ({p(100 * total_bad / total_in)}). The quality score rose from {taxi['score_before']:.2f} to {taxi['score_after']:.2f} for the taxi data and from {retail['score_before']:.2f} to {retail['score_after']:.2f} for the retail data. "
  f"The streaming pipeline checked {n(STREAM['rows_in'])} further records in {len(BATCHES)} micro-batches with the same rules. The framework also records lineage and metadata for every run and shows all results in an interactive dashboard.")

h("1. Introduction")
h("1.1 Problem", 2)
t("Decisions based on data are only as good as the data. In a large pipeline, a faulty device, a changed file format or a repeated upload can add thousands of bad records. Checking by hand is not possible at this scale. Deleting bad records silently is also risky, because nobody can later explain what was removed or why.")
h("1.2 Objectives", 2)
bullets(["Profile large datasets and measure their quality.", "Check missing values, ranges, duplicates, schemas and references with configurable rules.", "Move invalid records to quarantine together with the reasons.",
         "Apply the same rules to batch and streaming data.", "Record lineage and metadata, so every result can be traced.", "Measure quality before and after cleaning, and test how the framework scales.", "Present the results in an interactive dashboard."])

h("2. Datasets")
t("Both datasets are real and public. No values were changed before processing. The retail workbook was only converted from Excel to CSV so that Spark could read it.")
files = {d: INFO[d]["sources"] for d in NAMES}
table("Datasets used", ["Dataset", "Records", "Period", "Use", "License"], [
    ["NYC Yellow Taxi trips", n(taxi["rows_in"]), "January and February 2025", "Batch and scalability", "Public city data"],
    ["NYC Yellow Taxi trips", n(STREAM["rows_in"]), "March 2025, sampled across the file", "Streaming", "Public city data"],
    ["UCI Online Retail II", n(retail["rows_in"]), "December 2009 to December 2011", "Batch", "CC BY 4.0"]], [4, 2.6, 4.4, 3.2, 2.4], (1,))
t("Two reference tables support the referential checks. The first is the official Taxi Zone Lookup table. The second is a list of 40 countries that was prepared for this project, using the names found in the retail data that refer to real countries or territories.")

h("3. System design")
h("3.1 Architecture", 2)
figure(architecture(), "Architecture of the framework. The dashed line shows data used only for checking.")
bullets([("Ingest", "raw files are checked against the expected schema, converted to the right types and stored as bronze Parquet data."),
         ("Profile", "Spark measures missing values, distinct values, ranges and percentiles for every column."),
         ("Validate", "the rule engine checks every record and lists all the rules it failed."),
         ("Split", "records that fail an error rule go to quarantine. All others go to the clean data."),
         ("Verify", "the same rules run again on the clean data, which gives the score after cleaning."),
         ("Record", "metrics, lineage and metadata are saved to SQLite, which is the only source the dashboard reads.")], "List Number")
h("3.2 Technologies", 2)
table("Technologies", ["Part", "Technology", "Reason"], [
    ["Processing", f"Apache Spark {taxi['spark_version']} (PySpark)", "Handles batch and streaming with one API"],
    ["Data storage", "Apache Parquet", "Compressed and column-based, so checks read only what they need"],
    ["Metadata storage", "SQLite", "Needs no server and is easy to submit with the project"],
    ["Rules", "YAML", "Rules can change without changing code"],
    ["Backend", "FastAPI", "Small and fast API over the saved results"],
    ["Dashboard", "React and Apache ECharts", "Interactive pages and charts"],
    ["Testing", "pytest", "Checks every rule type on small known data"]], [3.2, 5.4, 8])
t("Kafka was not used because the project runs on one laptop with 8 GB of memory. Spark's file source gives the same micro-batch processing model. Kafka could replace it by changing how the stream is read, while the rule engine stays the same.")

h("4. Method")
h("4.1 Quality rules", 2)
t(f"The framework has {len(RULES['nyc_taxi'])} rules for the taxi data and {len(RULES['online_retail'])} for the retail data. They cover five quality dimensions. An error rule sends a record to quarantine. A warning rule flags the record but keeps it, because the record is still useful.")
table("Quality dimensions", ["Dimension", "Question", "Example"], [
    ["Completeness", "Is the value present?", "The customer ID is not missing"], ["Validity", "Is the value in the allowed range or format?", "The fare is between 0 and 1000 USD"],
    ["Consistency", "Do the values agree with each other?", "The drop-off is after the pickup"], ["Uniqueness", "Is the record new?", "The invoice line is not an exact repeat"],
    ["Referential", "Does the value exist in the reference data?", "The zone is in the official zone table"]], [3.2, 6.6, 6.8])
h("4.2 Duplicate detection", 2)
t("Comparing every record with every other record would be far too slow. The framework calculates a 64-bit hash of the chosen columns and groups by it. The first copy is kept and later copies fail. The hash also includes which columns are empty, so that a missing value in one column is not confused with a missing value in another. Two different records could share a hash in theory, but this is extremely unlikely at this data size.")
h("4.3 Quality score", 2)
t("The score of a dimension is the share of its checks that passed, multiplied by 100. The overall score is a weighted average: completeness 25%, validity 25%, consistency 20%, uniqueness 15% and referential 15%. The weights are in the configuration file. Each dimension averages over all its rules, so one serious problem can be hidden by rules that pass. For this reason the results also show failures per rule and the share of records removed.")
h("4.4 Reliability", 2)
bullets(["A run fails if the input records do not equal the clean records plus the quarantined records.", "A run fails if any clean record still breaks an error rule.",
         "New output replaces old output only after it is completely written.", "Each streaming batch is stored under its own number, so a repeated batch does not count twice."])

h("5. Results")
h("5.1 Overall results", 2)
table("Batch results", ["Dataset", "Records in", "Clean", "Quarantined", "Removed", "Before", "After"], [
    [NAMES[d], n(RUN[d]["rows_in"]), n(RUN[d]["rows_clean"]), n(RUN[d]["rows_quarantined"]), p(100 * RUN[d]["rows_quarantined"] / RUN[d]["rows_in"]), f"{RUN[d]['score_before']:.2f}", f"{RUN[d]['score_after']:.2f}"] for d in NAMES],
    [4.2, 2.3, 2.3, 2.5, 2, 1.7, 1.7], range(1, 7))
figure(before_after(), "Scores before and after cleaning. The axis does not start at zero.")
t("Scores after cleaning are not exactly 100 because warning rules only flag records. Removing bad records raises the score by itself, so the improvement must be read together with the share of records removed.")
h("5.2 Problems found", 2)
figure(violations(), "Rules with the most failures in the raw data.")
rate = lambda rid, d: p(100 * FAILED[rid] / RUN[d]["rows_in"])
bullets([("Missing passenger counts", f"{n(FAILED['TX_C05'])} taxi trips ({rate('TX_C05', 'nyc_taxi')}) have no passenger count, and the same number have no rate code. This problem alone does not reject a trip, because its times, zones and fares can still be used."),
         ("Fares outside the allowed range", f"{n(FAILED['TX_V02'])} trips have a fare below 0 or above 1000 USD. Some negative fares may be refunds or corrections, so quarantine is safer than deletion."),
         ("Invalid distances", f"{n(FAILED['TX_V01'])} trips have a distance of zero or less, or above 200 miles."),
         ("Missing customer IDs", f"{n(FAILED['RT_C04'])} retail lines ({rate('RT_C04', 'online_retail')}) have no customer ID. This is the main reason so many retail records are quarantined."),
         ("Repeated lines", f"{n(FAILED['RT_U01'])} retail lines are exact repeats. The taxi data has {n(FAILED['TX_U01'])} exact repeats."),
         ("Unknown countries", f"{n(FAILED['RT_R01'])} retail lines have a country value that is not in the reference list, such as Unspecified or European Community. All taxi zones exist in the official table.")])
t("The customer ID rule is strict because the clean retail data is meant for customer analysis. For total sales, these lines would still be useful. Changing the rule to a warning takes one word in the configuration file.")
h("5.3 Streaming results", 2)
first, last = BATCHES[:-2], BATCHES[-2:]
t(f"The stream processed {n(STREAM['rows_in'])} records from March 2025 in {len(BATCHES)} micro-batches and quarantined {n(STREAM['rows_quarantined'])} ({p(100 * STREAM['rows_quarantined'] / STREAM['rows_in'])}). The stream was stopped on purpose after three batches and then continued from its checkpoint, without losing or repeating a batch.")
figure(stream_chart(), "Quality score and processing time per micro-batch. The score axis does not start at zero.")
fails = lambda bs, rid: sum(json.loads(b["failures"])[rid]["failed"] for b in bs)
t(f"The score of the first {len(first)} batches is between {min(b['score'] for b in first):.2f} and {max(b['score'] for b in first):.2f}. The last two batches fall to {last[0]['score']:.2f} and {last[1]['score']:.2f}. In them, {n(fails(last, 'TX_C05'))} of {n(sum(b['rows_in'] for b in last))} records have no passenger count, compared with {n(fails(first, 'TX_C05'))} in all earlier batches. The source file stores these incomplete records together near its end. Checking each batch makes such a sudden change visible at once. The first batch after each start is slower because Spark is still warming up.")
h("5.4 Detection accuracy", 2)
t(f"Real data does not say which records are wrong. To test the rules, known errors were added to a separate copy of clean records. This copy was never mixed with the real results. For error types covered by a rule, the framework caught {n(caught)} of {n(injected)} added errors ({p(100 * caught / injected)}).")
table("Detection of added errors", ["Dataset", "Error added", "Covered by a rule", "Added", "Caught", "Recall"], [
    [NAMES[a["dataset"]], a["error_type"], "Yes" if a["detectable"] else "No", n(a["injected"]), n(a["caught"]), p(100 * a["caught"] / a["injected"], 1)] for a in ACC], [4, 5.6, 2.6, 1.6, 1.6, 1.6], (3, 4, 5))
t(f"A high recall is expected here, because the added errors match the rules. No unchanged record was flagged by mistake, which is also expected, because those records had already passed every rule. The test shows that the engine works correctly, not that it finds every error in real data. The error types outside the rules make this limit clear: {n(sum(a['caught'] for a in hidden))} of {n(sum(a['injected'] for a in hidden))} were caught. A wrong but believable price needs other methods, such as statistical anomaly detection.")

h("6. Scalability")
t(f"The test measured the main work of the pipeline: reading, checking all {len(RULES['nyc_taxi'])} rules, splitting and writing. Each setting ran {len(next(iter(BENCH.values())))} times after a warm-up. The laptop has an Intel Core i5-6300U processor with 2 physical cores and 4 threads, and 8 GB of memory.")
figure(scaling(), "Runtime by data size, and speedup by number of threads.")
table("Scalability measurements", ["Rows", *[f"{x} thread{'s' if x > 1 else ''} (s)" for x in THREADS], *[f"Speedup, {x} threads" for x in THREADS if x > 1]],
      [[n(s), *[f"{MEAN[(s, x)]:.1f}" for x in THREADS], *[f"{speed[(s, x)]:.2f}x" for x in THREADS if x > 1]] for s in SIZES], [3, 2.6, 2.6, 2.6, 2.9, 2.9], range(6))
small, big = SIZES[0], SIZES[-1]
growth = {x: MEAN[(big, x)] / MEAN[(small, x)] for x in THREADS}
t(f"With {big // small} times more rows, the runtime grew {growth[1]:.1f} times on 1 thread and {growth[top_t]:.1f} times on {top_t} threads. "
  f"The highest rate was {n(best[0] / MEAN[best])} rows per second, with {best[1]} thread{'s' if best[1] > 1 else ''} and {n(best[0])} rows. For the largest dataset, {top_t} threads were {speed[(big, top_t)]:.2f} times as fast as 1 thread.")
fast = min(THREADS, key=lambda x: MEAN[(big, x)])
spread = max(BENCH, key=lambda k: max(BENCH[k]) / min(BENCH[k]))
t(f"For the largest dataset, {fast} threads gave the shortest mean time. The processor has only two physical cores, so 4 threads share the same two cores, disk and memory, and add little or nothing. The speedup is therefore well below the number of threads.")
t(f"Repeated runs were not identical. The largest difference was at {n(spread[0])} rows and {spread[1]} threads, where the runs took {min(BENCH[spread]):.1f} and {max(BENCH[spread]):.1f} seconds. Small differences between settings should not be overinterpreted. These results describe scaling on a single machine. They do not prove how the framework would perform on a cluster, although the same Spark code can run on one.")

h("7. Data governance")
bullets([("Lineage", "each run stores a graph of its source files, steps and outputs with record counts."), ("Metadata catalog", "each dataset has its owner, license, source, columns, storage locations and the rules that protect each column."),
         ("Rule versions", "each run stores a version code calculated from its rule file, so a score can always be linked to the exact rules that produced it."), ("Run history", "every run is kept with its status and duration, including failed runs."),
         ("Quarantine", "rejected records are kept with the list of failed rules, so they can be reviewed or corrected later.")])

h("8. Dashboard")
t("The dashboard has nine pages: Overview, Profiling, Rules and violations, Quarantine explorer, Before vs after, Lineage, Metadata catalog, Live streaming and Scalability. It shows only saved results. If a result does not exist, the page says so and shows no example numbers.")
for name, text in (("overview", "Overview page"), ("rules", "Rules and violations page"), ("quarantine", "Quarantine explorer"), ("lineage", "Lineage page"), ("streaming", "Live streaming page"), ("scalability", "Scalability page")):
    figure(SHOTS / f"{name}.png", text, 15.6)

h("9. Limitations and future work")
bullets(["Rules find only the errors they describe. Believable but wrong values pass.", "Range limits, such as a maximum trip of 200 miles, are reasonable choices and not official limits.", "Duplicate detection finds exact repeats, not near repeats.",
         "The stream replays real records from files. It does not connect to a live source.", "Scalability was tested on one machine only.", "Future work could add anomaly detection, a Kafka source, a cluster test and a way to correct quarantined records and return them to the clean data."])

h("10. Conclusion")
t(f"The project delivers one framework that checks batch and streaming data with the same rules. It processed {n(total_in)} real records in batch mode and explained each of the {n(total_bad)} rejections. The results show that public data can have serious gaps, such as missing customer IDs in {rate('RT_C04', 'online_retail')} of the retail lines. Keeping rejected records with their reasons, together with lineage and rule versions, makes the cleaning process open and repeatable.")

h("11. Running the project")
t("Open the project folder in VS Code, open a terminal and run the commands below. The saved results are included, so the dashboard works without processing the data again. The README has the full instructions.")
table("Commands", ["Command", "Purpose"], [[".\\run.bat dashboard", "Opens the dashboard at http://localhost:8000"], [".\\run.bat setup", "Installs packages and downloads the data"], [".\\run.bat batch", "Runs both batch pipelines"],
      [".\\run.bat stream", "Runs the streaming pipeline"], [".\\run.bat accuracy", "Runs the detection accuracy test"], [".\\run.bat benchmark", "Runs the scalability test"], [".\\run.bat test", "Runs the automated tests"]], [5.5, 11])

h("References and links")
bullets([
    "New York City Taxi and Limousine Commission. TLC Trip Record Data. https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page",
    "New York City Taxi and Limousine Commission. Taxi Zone Lookup Table. https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv",
    "UCI Machine Learning Repository. Online Retail II. https://archive.ics.uci.edu/dataset/502/online+retail+ii",
    "Copy of the UCI workbook used for the download. Its size and CRC-32 checksum match the official UCI file. https://huggingface.co/datasets/michaelmallari/online-retail-ii",
    "Apache Spark. Structured Streaming Programming Guide. https://spark.apache.org/docs/latest/structured-streaming-programming-guide.html",
    "Apache Parquet. https://parquet.apache.org", "FastAPI. https://fastapi.tiangolo.com", "React. https://react.dev", "Apache ECharts. https://echarts.apache.org",
    "Hadoop files for Windows. https://github.com/kontext-tech/winutils"], "List Number 2")

# The contents list is a Word field. Its headings are written now, and Word adds page numbers when the field is updated.
field(toc_par, 'TOC \\o "1-2" \\h \\z')
result = next(x for x in toc_par.runs if x.text.startswith("Right-click"))
result.text = ""
for i, x in enumerate(x for x in doc.paragraphs if x.style.name in ("Heading 1", "Heading 2")):
    if i:
        result.add_break()
    result.add_text(("      " if x.style.name == "Heading 2" else "") + x.text)
out = ROOT / "docs" / "Project_Report.docx"
doc.save(out)
print(f"saved {out}")
