"""Static HTML dashboard: renders the audit log and the run summary as a
single self-contained file (no server, no JavaScript dependencies).
"""

from __future__ import annotations

import html
import json

TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Sentinel — run dashboard</title>
<style>
body{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;
padding:0 1rem;color:#1a1a1a}
h1{font-size:1.4rem}table{border-collapse:collapse;width:100%;font-size:.85rem}
td,th{border:1px solid #ddd;padding:.35rem .5rem;text-align:left}
th{background:#f2f2f2}.neg{color:#b00020}.pos{color:#0a7a2f}
code{background:#f2f2f2;padding:.1rem .3rem}
</style></head><body>
<h1>Sentinel — guardrailed trading agent: run dashboard</h1>
<p>Simulated execution only. No real funds move.</p>
<h2>Summary</h2>
<table>%SUMMARY_ROWS%</table>
<h2>Decisions (%N% events)</h2>
<table><tr><th>time (UTC)</th><th>event</th><th>detail</th></tr>%EVENT_ROWS%</table>
<p>Full audit trail: <code>audit.jsonl</code> (one JSON object per line).</p>
</body></html>
"""


def _fmt(value):
    if isinstance(value, float):
        return f"{value:,.4f}"
    return html.escape(str(value))


def render(summary: dict, events: list[dict]) -> str:
    summary_rows = "".join(
        f"<tr><th>{html.escape(str(k))}</th><td>{_fmt(v)}</td></tr>"
        for k, v in summary.items())
    event_rows = ""
    for e in events:
        detail = {k: v for k, v in e.items() if k not in ("ts", "event")}
        event_rows += ("<tr><td>{}</td><td>{}</td><td>{}</td></tr>").format(
            html.escape(str(e.get("ts", ""))),
            html.escape(str(e.get("event", ""))),
            html.escape(json.dumps(detail)))
    return (TEMPLATE.replace("%SUMMARY_ROWS%", summary_rows)
                    .replace("%N%", str(len(events)))
                    .replace("%EVENT_ROWS%", event_rows))


def build(summary: dict, audit_path: str, out_path: str) -> str:
    events = []
    with open(audit_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(render(summary, events))
    return out_path
