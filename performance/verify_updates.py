"""Observe native test IDs under HTTP load; compare final distinct-POP counts."""

import argparse
import json
import re
import time
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from performance.safety import load_config, http_session
from performance.mssql_fixtures import connect, validate_run, alarm_id


class AlarmRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = Counter()
        self.row = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = set()
        if self.row is not None:
            identity = dict(attrs).get("data-id")
            if identity:
                self.row.add(identity.lower())

    def handle_endtag(self, tag):
        if tag == "tr" and self.row is not None:
            self.ids.update(self.row)
            self.row = None


def crc_oracle(conn):
    # Counts POP mappings once; unlinked alarms count as individual joined rows,
    # matching the documented card definition rather than COUNT(alarm rows).
    with conn.cursor(as_dict=True) as cur:
        cur.execute("""SELECT pop.NAME AS pop_name,pop.NCODE AS pop_code
            FROM noc.TBL_PPD p LEFT JOIN noc.TBL_ISPDEV isp ON isp.IP=p.IPAddress
            LEFT JOIN noc.TBL_POP pop ON pop.NCODE=isp.CODE
            WHERE p.AlarmName='TCT_CRC' AND (p.Status=1 OR p.RestoredTime IS NULL)""")
        rows = cur.fetchall()
    pops = {(r["pop_name"], r["pop_code"]) for r in rows if r["pop_name"] and r["pop_code"]}
    return len(pops) + sum(not (r["pop_name"] and r["pop_code"]) for r in rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--seconds", type=int, default=360)
    p.add_argument("--poll-seconds", type=float, default=2)
    p.add_argument("--freshness-seconds", type=float, default=10)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    config = load_config(args.config)
    run = json.loads(Path(args.run).read_text(encoding="utf-8"))
    validate_run(config, run)
    if args.poll_seconds <= 0 or args.seconds < 1:
        raise ValueError("Positive observation timing required")
    pending = {}
    known = set()
    latencies = []
    errors = 0
    duplicates = set()
    done = False
    summary_ok = False
    endpoint = next(e for e in config["endpoints"] if e["name"] == "active_alarms")
    summary = next(e for e in config["endpoints"] if e["name"] == "summary")
    conn = connect(config)
    conn.autocommit(True)
    start = time.monotonic()
    offset = 0
    try:
        with http_session() as session:
            while time.monotonic() - start < args.seconds:
                events_path = Path(run["events_file"])
                if events_path.exists():
                    with events_path.open(encoding="utf-8") as events:
                        events.seek(offset)
                        while True:
                            line = events.readline()
                            if not line:
                                break
                            if not line.endswith("\n"):
                                break  # writer has not finished this line
                            event = json.loads(line)
                            offset = events.tell()
                            if event.get("done"):
                                done = True
                                continue
                            if event["id"] != alarm_id(run, event["index"]):
                                raise ValueError("Event journal contains an ID outside this run")
                            if event["id"] not in known:
                                known.add(event["id"])
                                pending[event["id"]] = event["committed_at"]
                try:
                    response = session.get(
                        config["base_url"].rstrip("/") + endpoint["path"],
                        timeout=(5, 20),
                        allow_redirects=False,
                    )
                    if response.status_code != 200 or endpoint["marker"] not in response.text:
                        raise ValueError("Alarm page unavailable or login redirect")
                    rows = AlarmRows()
                    rows.feed(response.text)
                    observed = time.time()
                    for identity in list(pending):
                        if rows.ids[identity]:
                            latencies.append(observed - pending.pop(identity))
                    duplicates.update(
                        identity
                        for identity, count in rows.ids.items()
                        if count > 1 and identity in known
                    )
                    if done and not pending:
                        before = crc_oracle(conn)
                        count_response = session.get(
                            config["base_url"].rstrip("/") + summary["path"],
                            timeout=(5, 20),
                            allow_redirects=False,
                        )
                        match = re.search(
                            r'data-badge-key="tct_crc"[^>]*>\s*(\d+)', count_response.text
                        )
                        after = crc_oracle(conn)
                        summary_ok = (
                            count_response.status_code == 200
                            and bool(match)
                            and before == after == int(match.group(1))
                        )
                        if summary_ok:
                            break
                except (ValueError, __import__("requests").RequestException):
                    errors += 1
                time.sleep(args.poll_seconds)
    finally:
        conn.rollback()
        conn.close()
    result = {
        "committed_observed_ids": len(known),
        "seen": len(latencies),
        "missing": len(pending),
        "duplicate_ids": sorted(duplicates),
        "request_errors": errors,
        "generator_done": done,
        "summary_matches_stable_source_oracle": summary_ok,
        "max_visibility_seconds": max(latencies, default=None),
        "over_freshness_limit": sum(value > args.freshness_seconds for value in latencies),
        "freshness_limit_seconds": args.freshness_seconds,
    }
    passed = (
        done
        and bool(known)
        and not pending
        and not duplicates
        and not errors
        and summary_ok
        and result["over_freshness_limit"] == 0
    )
    result["passed"] = passed
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
