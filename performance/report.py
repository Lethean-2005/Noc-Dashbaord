"""Convert a k6 summary into an endpoint CSV and a reviewable Markdown report."""

import argparse
import csv
import json
from pathlib import Path


def build(summary):
    spec = summary["noc"]
    metrics = summary["metrics"]
    kind = spec["test_type"]
    users = (
        200
        if kind == "spike"
        else (400 if kind == "stress" else (1 if kind == "smoke" else spec["normal_users"]))
    )
    rows = []
    for name in spec["endpoints"]:
        duration = metrics.get("endpoint_" + name, {}).get("values", {})
        errors = metrics.get("errors_" + name, {}).get("values", {})
        requests = metrics.get("requests_" + name, {}).get("values", {})
        rows.append(
            {
                "endpoint": name,
                "users_or_ramp_max": users,
                "p95_ms": duration.get("p(95)"),
                "error_rate": errors.get("rate"),
                "requests_per_second": requests.get("rate"),
                "request_count": requests.get("count", 0),
            }
        )
    stages = []
    for index, target in enumerate(spec.get("stress_targets", [])):
        values = metrics.get("stress_phase_" + str(index), {}).get("values", {})
        errors = metrics.get("stress_errors_" + str(index), {}).get("values", {})
        p95 = values.get("p(95)")
        rate = errors.get("rate")
        stages.append(
            {
                "ramp_target": target,
                "p95_ms": p95,
                "error_rate": rate,
                "passed": p95 is not None
                and rate is not None
                and p95 < spec["p95_ms"]
                and rate < spec["error_rate"],
            }
        )
    return rows, stages


def main():
    p = argparse.ArgumentParser()
    p.add_argument("summary")
    p.add_argument("--output", required=True)
    args = p.parse_args()
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    rows, stages = build(summary)
    folder = Path(args.output)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "endpoints.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    text = [
        "# NOC performance results",
        "",
        "Record staging build, hardware, database size, active/history ratio and test time here.",
        "",
        "| Endpoint | Users / ramp max | p95 ms | Error rate | Requests/s | Requests |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        text.append("| " + " | ".join(str(value) for value in row.values()) + " |")
    if stages:
        text += [
            "",
            "## Stress ramp observations",
            "",
            "A ramp target is not a proven steady-state capacity. Confirm a candidate level with a constant-user run.",
            "",
        ]
        for stage in stages:
            text.append("- " + json.dumps(stage))
    text += [
        "",
        "## Data visibility",
        "",
        "Attach verify_updates output: max visibility, missing/duplicate IDs, and summary oracle result.",
        "An HTTP-only pass does not prove freshness or full browser rendering speed.",
        "",
        "## Bottlenecks and fixes, highest impact first",
        "",
        "| Priority | Evidence | Bottleneck | Fix | Retest / owner |",
        "|---|---|---|---|---|",
        "| 1 | Fill in actual plan / monitoring data | | | |",
        "| 2 | | | | |",
        "| 3 | | | | |",
        "",
        "Review CPU, RSS trend, pool/DB connections, idle transactions, blocked queries, sort spills and source-sync durations.",
        "For soak tests compare memory/connection levels after warmup and after load ends; rising RSS alone does not prove a leak.",
        "",
    ]
    (folder / "report.md").write_text("\n".join(text), encoding="utf-8")
    print("Wrote report to", folder)


if __name__ == "__main__":
    main()
