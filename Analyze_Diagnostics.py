"""Create a readable diagnostics summary from Diagnostics/events.jsonl.

Run with --include-archive to also read the compressed history in Diagnostics/archive/."""
import gzip
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "Diagnostics" / "events.jsonl"
OUTPUT = ROOT / "Diagnostics" / "diagnostics_report.txt"

if not SOURCE.exists():
    print("No diagnostics yet. Run Chrome_Opener first.")
    raise SystemExit(0)

records = []

def read_lines(opener, path):
    with opener(path) as f:
        for line_no, line in enumerate(f, 1):
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                records.append({"event": "invalid_json_line", "line": line_no})

if "--include-archive" in sys.argv:
    archive_dir = ROOT / "Diagnostics" / "archive"
    for archived in sorted(archive_dir.glob("events_*.jsonl*")) if archive_dir.exists() else []:
        if archived.suffix == ".gz":
            read_lines(lambda p: gzip.open(p, "rt", encoding="utf-8", errors="replace"), archived)
        else:
            read_lines(lambda p: p.open("r", encoding="utf-8", errors="replace"), archived)
read_lines(lambda p: p.open("r", encoding="utf-8", errors="replace"), SOURCE)

events = Counter(r.get("event", "unknown") for r in records)
scans = [r for r in records if r.get("event") == "window_scan"]
latencies = [r.get("duration_ms") for r in scans if isinstance(r.get("duration_ms"), (int, float))]
results = Counter(r.get("result", "unknown") for r in scans)
resets = [r for r in records if r.get("event") == "reset_time_decision"]
errors = [r for r in records if r.get("event") in ("ui_scan_exception", "fatal_exception")]
fallbacks = [r for r in resets if not r.get("parsed")]

lines = [
    "CHROME OPENER - DIAGNOSTICS REPORT",
    "=" * 42,
    f"Total diagnostic records: {len(records)}",
    f"Window scans: {len(scans)}",
    f"Scan results: {dict(results)}",
]
if latencies:
    lines += [f"Scan duration ms: min={min(latencies):.1f}, median={statistics.median(latencies):.1f}, max={max(latencies):.1f}"]
lines += [
    f"Reset decisions: {len(resets)}",
    f"Fallback reset decisions (could not parse time): {len(fallbacks)}",
    f"UI scan / fatal errors: {len(errors)}",
    "",
    "EVENT COUNTS",
]
for name, count in events.most_common():
    lines.append(f"{name}: {count}")
if errors:
    lines += ["", "RECENT ERRORS"]
    for item in errors[-20:]:
        lines.append(f"{item.get('timestamp','')} | {item.get('event')} | {item.get('error','')}")
lines += [
    "",
    "HOW TO USE THIS REPORT",
    "- Many 'unreadable' scans: check Chrome accessibility/UI Automation and page loading.",
    "- High scan max/median: reduce concurrent profiles or inspect slow windows.",
    "- Many reset fallbacks: capture the exact reset wording and improve the parser safely.",
    "- Repeated exceptions: share this report plus events.jsonl for debugging.",
    "",
    "Privacy: page text/content is not written to this diagnostic file. Profile labels and window handles may appear.",
]
OUTPUT.write_text("\n".join(lines), encoding="utf-8")
print(f"Report created: {OUTPUT}")
print("\n".join(lines))
