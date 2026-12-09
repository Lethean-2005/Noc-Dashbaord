"""Acknowledge only IDs proven to belong to one generated staging run."""

import argparse
import json
import re
from pathlib import Path
from performance.safety import load_config, http_session
from performance.mssql_fixtures import connect, validate_run, require_writes, alarm_id


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--index", type=int)
    p.add_argument("--export")
    p.add_argument("--verify-file")
    args = p.parse_args()
    config = load_config(args.config)
    run = json.loads(Path(args.run).read_text(encoding="utf-8"))
    validate_run(config, run)
    conn = connect(config)
    try:
        if args.export:
            with conn.cursor(as_dict=True) as cur:
                cur.execute(
                    "SELECT TOP 100 ID,PROBLEM_DETAILS FROM noc.TBL_PPD WHERE DeviceName=%s AND IPAddress=%s AND Status=1 ORDER BY ID",
                    (run["marker"], run["ip"]),
                )
                records = []
                for row in cur.fetchall():
                    index = int(row["PROBLEM_DETAILS"].rsplit(" ", 1)[1])
                    if str(row["ID"]).lower() != alarm_id(run, index):
                        raise ValueError("Source ID does not match the generated test sequence")
                    records.append({"id": alarm_id(run, index), "index": index})
            Path(args.export).write_text(
                json.dumps(
                    {"base_url": config["base_url"], "marker": run["marker"], "records": records}
                ),
                encoding="utf-8",
            )
            print("Exported verified test IDs:", len(records))
            return
        if args.verify_file:
            fixture = json.loads(Path(args.verify_file).read_text(encoding="utf-8"))
            if (
                fixture["base_url"] != config["base_url"]
                or fixture["marker"] != run["marker"]
                or not fixture["records"]
            ):
                raise ValueError("Invalid acknowledgment manifest")
            with conn.cursor() as cur:
                for record in fixture["records"]:
                    if record["id"] != alarm_id(run, record["index"]):
                        raise ValueError("Non-test ID")
                    cur.execute(
                        "SELECT ACK,NOTE FROM noc.TBL_PPD WHERE ID=%s AND DeviceName=%s AND IPAddress=%s",
                        (record["id"], run["marker"], run["ip"]),
                    )
                    row = cur.fetchone()
                    if not row or row[0] is None or run["marker"] not in (row[1] or ""):
                        raise ValueError("Expected test acknowledgment is missing")
            print("All exported test acknowledgments verified")
            return
        if args.index is None or args.index < 0:
            raise ValueError("Supply a nonnegative test --index")
        require_writes()
        identity = alarm_id(run, args.index)
        with conn.cursor() as cur:
            cur.execute("SELECT DeviceName,IPAddress FROM noc.TBL_PPD WHERE ID=%s", (identity,))
            record = cur.fetchone()
            if not record or record != (run["marker"], run["ip"]):
                raise ValueError("Alarm is absent or does not belong to this test run")
        with http_session() as session:
            base = config["base_url"].rstrip("/")
            page = session.get(base + "/", timeout=(5, 30), allow_redirects=False)
            token = re.search(r'<meta[^>]*name="csrf-token"[^>]*content="([^"]+)"', page.text)
            if page.status_code != 200 or not token:
                raise ValueError("Missing staging CSRF/session")
            response = session.post(
                base + "/alarms/acknowledge",
                data={
                    "csrf_token": token.group(1),
                    "id": identity,
                    "source": "tct",
                    "username": "NOC_PERF",
                    "note": run["marker"] + " acknowledge test",
                    "tt_inc_wo_id": "",
                },
                headers={"Referer": base + "/"},
                timeout=(5, 30),
                allow_redirects=False,
            )
            if response.status_code != 302:
                raise ValueError("Acknowledge did not return its expected redirect")
        conn.rollback()  # read the committed write from a fresh transaction
        with conn.cursor() as cur:
            cur.execute(
                "SELECT NOTE,ACK FROM noc.TBL_PPD WHERE ID=%s AND DeviceName=%s",
                (identity, run["marker"]),
            )
            row = cur.fetchone()
            if not row or run["marker"] not in (row[0] or "") or row[1] is None:
                raise ValueError("HTTP response did not result in the expected tagged source write")
        print("Tagged alarm acknowledgment verified")
    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    main()
