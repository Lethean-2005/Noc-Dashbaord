"""Tagged native MSSQL fixtures. Never loads the dashboard .env or deletes untagged rows."""

import argparse
import json
import os
import random
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from performance.safety import load_config

TABLES = ("noc.TBL_POP", "noc.TBL_ISPDEV", "noc.TBL_PPD")


def connect(config):
    import pymssql

    spec = config["mssql"]
    host = os.environ.get("NOC_PERF_MSSQL_HOST", "")
    database = os.environ.get("NOC_PERF_MSSQL_DATABASE", "")
    if (
        host != spec["expected_host"]
        or database != spec["expected_database"]
        or spec.get("required_database_marker", "staging").lower() not in database.lower()
    ):
        raise ValueError("MSSQL target must match the isolated staging host/database")
    denied = set(config["safety"].get("production_hosts", [])) | {"172.16.8.145", "172.16.101.185"}
    if host in denied:
        raise ValueError("Production MSSQL host is forbidden")
    import socket

    if {r[4][0] for r in socket.getaddrinfo(host, 1433)} & denied:
        raise ValueError("MSSQL name resolves to a protected production address")
    conn = pymssql.connect(
        server=host,
        database=database,
        user=os.environ["NOC_PERF_MSSQL_USER"],
        password=os.environ["NOC_PERF_MSSQL_PASSWORD"],
        login_timeout=5,
        timeout=30,
    )
    with conn.cursor() as cur:
        cur.execute("SELECT DB_NAME()")
        if cur.fetchone()[0] != spec["expected_database"]:
            conn.close()
            raise ValueError("Unexpected MSSQL database")
    return conn


def require_writes():
    if os.environ.get("NOC_PERF_ALLOW_WRITES") != "TEST_DATA_ONLY":
        raise ValueError("Set NOC_PERF_ALLOW_WRITES=TEST_DATA_ONLY for tagged test writes")


def metadata(conn, table):
    if table not in TABLES:
        raise ValueError("Unknown fixture table")
    with conn.cursor(as_dict=True) as cur:
        cur.execute(
            """SELECT c.name,t.name AS type_name,c.max_length,c.is_nullable,
            c.is_identity,c.is_computed,c.default_object_id
            FROM sys.columns c JOIN sys.types t ON t.user_type_id=c.user_type_id
            WHERE c.object_id=OBJECT_ID(%s) ORDER BY c.column_id""",
            (table,),
        )
        rows = cur.fetchall()
    if not rows:
        raise ValueError("Missing staging table " + table)
    return {row["name"]: row for row in rows}


def checked_values(columns, values):
    unknown = set(values) - set(columns)
    if unknown:
        raise ValueError("Unknown fixture columns: " + ",".join(sorted(unknown)))
    required = {
        name
        for name, col in columns.items()
        if not col["is_nullable"]
        and not col["is_identity"]
        and not col["is_computed"]
        and not col["default_object_id"]
        and col["type_name"] not in ("timestamp", "rowversion")
    }
    missing = required - set(values)
    if missing:
        raise ValueError(
            "Supply staging defaults for required columns: " + ",".join(sorted(missing))
        )
    for name, value in values.items():
        col = columns[name]
        if isinstance(value, str) and col["type_name"] in ("varchar", "nvarchar", "char", "nchar"):
            size = col["max_length"] // (2 if col["type_name"].startswith("n") else 1)
            if size >= 0 and len(value) > size:
                raise ValueError("Fixture value exceeds column length: " + name)
    return values


def insert_many(conn, table, columns, rows):
    if not rows:
        return
    names = list(rows[0])
    for row in rows:
        checked_values(columns, row)
        if list(row) != names:
            raise ValueError("Inconsistent batch columns")
    sql = (
        "INSERT INTO "
        + table
        + " ("
        + ",".join("[" + n.replace("]", "]]") + "]" for n in names)
        + ") VALUES ("
        + ",".join(["%s"] * len(names))
        + ")"
    )
    with conn.cursor() as cur:
        cur.executemany(sql, [tuple(row[n] for n in names) for row in rows])


def validate_run(config, run):
    identifier = uuid.UUID(run["run_id"])
    if (
        run["marker"] != "NOC_PERF_" + identifier.hex
        or run["base_url"] != config["base_url"]
        or run["database"] != config["mssql"]["expected_database"]
        or run["host"] != config["mssql"]["expected_host"]
    ):
        raise ValueError("Fixture manifest does not match this staging run")
    return identifier


def alarm_id(run, index):
    return str(uuid.uuid5(uuid.UUID(run["run_id"]), "alarm:" + str(index)))


def generate(config, conn, args):
    require_writes()
    if not 0 <= args.active_fraction <= 1 or args.rows < 1 or args.batch_size < 1 or args.rate < 0:
        raise ValueError("Invalid row, rate or active-fraction settings")
    identifier = uuid.uuid4()
    run = {
        "run_id": str(identifier),
        "marker": "NOC_PERF_" + identifier.hex,
        "base_url": config["base_url"],
        "database": config["mssql"]["expected_database"],
        "host": config["mssql"]["expected_host"],
        "pop_code": "P" + identifier.hex[:4],
        "ip": "198.18." + str(identifier.bytes[0]) + "." + str(1 + identifier.bytes[1] % 254),
    }
    destination = Path(args.output or ("performance/results/run-" + identifier.hex + ".json"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise ValueError("Run manifest exists; choose a new output path")
    run["events_file"] = str(destination.with_suffix(".events.jsonl").resolve())
    cols = {table: metadata(conn, table) for table in TABLES}
    defaults = config["mssql"].get("defaults", {})
    pop = {
        **defaults.get(TABLES[0], {}),
        "NAME": run["marker"],
        "NCODE": run["pop_code"],
        "Province": "Phnom Penh",
        "PRO_OWNER": "Telcotech",
    }
    device = {
        **defaults.get(TABLES[1], {}),
        "IP": run["ip"],
        "CODE": run["pop_code"],
        "Subscribers": 100,
        "Enterprise": 5,
        "IS_REMOVED": 0,
    }
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM noc.TBL_POP WHERE NCODE=%s", (run["pop_code"],))
        if cur.fetchone()[0]:
            raise ValueError("Test POP code collision; retry with a new run")
        cur.execute("SELECT COUNT(*) FROM noc.TBL_ISPDEV WHERE IP=%s", (run["ip"],))
        if cur.fetchone()[0]:
            raise ValueError("Test IP collision; retry with a new run")
    # Write cleanup metadata before committing any source fixtures.
    destination.write_text(json.dumps(run, indent=2), encoding="utf-8")
    insert_many(conn, TABLES[0], cols[TABLES[0]], [pop])
    insert_many(conn, TABLES[1], cols[TABLES[1]], [device])
    conn.commit()
    print("Fixture manifest:", destination, flush=True)
    rng = random.Random(identifier.int)
    begun = time.monotonic()
    with Path(run["events_file"]).open("x", encoding="utf-8") as events:
        for first in range(0, args.rows, args.batch_size):
            batch = []
            observed = []
            for index in range(first, min(first + args.batch_size, args.rows)):
                now = datetime.now(timezone(timedelta(hours=7))).replace(tzinfo=None)
                active = bool(args.rate) or rng.random() < args.active_fraction
                kind = (
                    "TCT_CRC"
                    if args.rate
                    else rng.choice(["TCT_CRC", "TCT_PORT", "TCT_CPU", "TCT_BANDWIDTH"])
                )
                down = now - timedelta(seconds=rng.randrange(0, 30 * 86400))
                restored = (
                    None if active else min(now, down + timedelta(minutes=rng.randrange(1, 240)))
                )
                row = {
                    **defaults.get(TABLES[2], {}),
                    "ID": alarm_id(run, index),
                    "DeviceName": run["marker"],
                    "IPAddress": run["ip"],
                    "AlarmName": kind,
                    "DownTime": down,
                    "RestoredTime": restored,
                    "Status": int(active),
                    "RTID": 100000000 + index,
                    "NOTE": run["marker"],
                    "PROBLEM_DETAILS": "Synthetic staging alarm " + str(index),
                }
                batch.append(row)
                if active and kind == "TCT_CRC":
                    observed.append({"index": index, "id": row["ID"]})
            if args.rate:
                # Rate limits committed rows. For 50/s use --batch-size 50 --rate 50.
                due = (first + len(batch)) / args.rate
                time.sleep(max(0, due - (time.monotonic() - begun)))
            insert_many(conn, TABLES[2], cols[TABLES[2]], batch)
            conn.commit()
            committed = time.time()
            for event in observed:
                events.write(json.dumps(dict(event, committed_at=committed)) + "\n")
            events.flush()
        events.write(json.dumps({"done": True, "rows": args.rows}) + "\n")
        events.flush()
    print(
        json.dumps(
            {
                "manifest": str(destination),
                "rows": args.rows,
                "seconds": round(time.monotonic() - begun, 2),
            }
        )
    )


def cleanup(config, conn, path, execute=False):
    run = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_run(config, run)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM noc.TBL_PPD WHERE DeviceName=%s AND IPAddress=%s",
            (run["marker"], run["ip"]),
        )
        count = cur.fetchone()[0]
        print("Tagged alarm rows:", count, "execute:", execute)
        if not execute:
            return
        require_writes()
        # Never remove inventory referenced by somebody else's alarms or devices.
        cur.execute(
            "SELECT COUNT(*) FROM noc.TBL_PPD WHERE IPAddress=%s AND (DeviceName<>%s OR DeviceName IS NULL)",
            (run["ip"], run["marker"]),
        )
        if cur.fetchone()[0]:
            raise ValueError("Other alarms reference this test IP; review manually")
        cur.execute(
            "SELECT COUNT(*) FROM noc.TBL_ISPDEV WHERE CODE=%s AND IP<>%s",
            (run["pop_code"], run["ip"]),
        )
        if cur.fetchone()[0]:
            raise ValueError("Other devices reference this test POP; review manually")
        cur.execute(
            "DELETE FROM noc.TBL_PPD WHERE DeviceName=%s AND IPAddress=%s",
            (run["marker"], run["ip"]),
        )
        cur.execute(
            "DELETE FROM noc.TBL_ISPDEV WHERE IP=%s AND CODE=%s", (run["ip"], run["pop_code"])
        )
        cur.execute(
            "DELETE FROM noc.TBL_POP WHERE NCODE=%s AND NAME=%s", (run["pop_code"], run["marker"])
        )
    conn.commit()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("schema")
    g = sub.add_parser("generate")
    g.add_argument("--rows", type=int, default=10000)
    g.add_argument("--batch-size", type=int, default=1000)
    g.add_argument("--rate", type=float, default=0)
    g.add_argument("--active-fraction", type=float, default=0.01)
    g.add_argument("--output")
    c = sub.add_parser("cleanup")
    c.add_argument("--run", required=True)
    c.add_argument("--execute", action="store_true")
    args = p.parse_args()
    config = load_config(args.config)
    conn = connect(config)
    try:
        if args.command == "schema":
            print(json.dumps({table: metadata(conn, table) for table in TABLES}, indent=2))
        elif args.command == "generate":
            generate(config, conn, args)
        else:
            cleanup(config, conn, args.run, args.execute)
    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    main()
