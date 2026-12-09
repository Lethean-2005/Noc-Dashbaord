"""Read-only PostgreSQL plans, pg_stat_statements and concurrent query timing."""

import argparse
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from sqlalchemy import text
from sqlalchemy.dialects import postgresql
from app.database.sql_loader import load_queries
from performance.safety import load_config, postgres_connect


def statement(spec):
    query = load_queries(spec["domain"])[spec["name"]]
    compiled = (
        text(query).bindparams(**spec.get("parameters", {})).compile(dialect=postgresql.dialect())
    )
    return str(compiled), compiled.params


def connection_snapshot(conn):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT current_setting('max_connections')::int,(SELECT count(*) FROM pg_stat_activity)"
        )
        maximum, used = cur.fetchone()
        cur.execute(
            "SELECT count(*) FILTER (WHERE state='active'),count(*) FILTER (WHERE state='idle in transaction'),count(*) FILTER (WHERE cardinality(pg_blocking_pids(pid))>0) FROM pg_stat_activity"
        )
        active, idle, blocked = cur.fetchone()
    return {
        "max_connections": maximum,
        "connections": used,
        "ratio": used / maximum,
        "active": active,
        "idle_in_transaction": idle,
        "blocked": blocked,
        "warning": used / maximum >= 0.8,
    }


def stats(conn):
    result = {"connections": connection_snapshot(conn)}
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT queryid,calls,total_exec_time,mean_exec_time,rows,left(query,240)
                FROM pg_stat_statements ORDER BY total_exec_time DESC LIMIT 10""")
            result["top_queries"] = [
                dict(zip(["queryid", "calls", "total_exec_ms", "mean_exec_ms", "rows", "sql"], r))
                for r in cur.fetchall()
            ]
    except Exception as exc:
        result["pg_stat_statements_unavailable"] = type(exc).__name__
        result["action"] = (
            "DBA must enable pg_stat_statements and grant staging read access; this tool does not install extensions."
        )
    return result


def percentile(values, fraction):
    if not values:
        return None
    values = sorted(values)
    return values[min(len(values) - 1, int((len(values) - 1) * fraction))]


def concurrent(config, clients, seconds):
    if not 1 <= clients <= 200 or not 1 <= seconds <= 3600:
        raise ValueError("Use 1-200 clients and 1-3600 seconds")
    check = postgres_connect(config)
    try:
        initial = connection_snapshot(check)
    finally:
        check.close()
    if initial["connections"] + clients >= initial["max_connections"] * 0.8:
        raise ValueError("Requested clients would approach 80% of max_connections; reduce clients")
    specs = config["queries"]
    samples = []
    counts = {"ok": 0, "errors": 0}
    lock = threading.Lock()
    start = time.monotonic()
    deadline = start + seconds

    def worker(number):
        conn = postgres_connect(config)
        try:
            index = number
            while time.monotonic() < deadline:
                spec = specs[index % len(specs)]
                index += 1
                sql, params = statement(spec)
                begun = time.monotonic()
                ok = True
                try:
                    with conn.cursor() as cur:
                        cur.execute(sql, params)
                        # Fetch all rows so execution is not confused with EXPLAIN cost.
                        while cur.fetchmany(1000):
                            pass
                except Exception:
                    ok = False
                elapsed = (time.monotonic() - begun) * 1000
                with lock:
                    counts["ok" if ok else "errors"] += 1
                    count = counts["ok"] + counts["errors"]
                    if len(samples) < 100000:
                        samples.append(elapsed)
                    else:
                        replacement = random.randrange(count)
                        if replacement < len(samples):
                            samples[replacement] = elapsed
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=clients) as pool:
        list(pool.map(worker, range(clients)))
    elapsed = time.monotonic() - start
    return dict(
        counts,
        clients=clients,
        seconds=elapsed,
        queries_per_second=counts["ok"] / elapsed,
        p95_ms=percentile(samples, 0.95),
        sampled_observations=len(samples),
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--mode", choices=["plans", "stats", "concurrent"], default="plans")
    p.add_argument(
        "--analyze", action="store_true", help="Actually executes each query in staging, read-only"
    )
    p.add_argument("--clients", type=int, default=5)
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    config = load_config(args.config)
    if args.mode == "concurrent":
        result = concurrent(config, args.clients, args.seconds)
    else:
        conn = postgres_connect(config)
        try:
            if args.mode == "stats":
                result = stats(conn)
            else:
                result = []
                for spec in config["queries"]:
                    sql, params = statement(spec)
                    prefix = (
                        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "
                        if args.analyze
                        else "EXPLAIN (FORMAT JSON) "
                    )
                    started = time.monotonic()
                    with conn.cursor() as cur:
                        cur.execute(prefix + sql, params)
                        plan = cur.fetchone()[0]
                    result.append(
                        {
                            "domain": spec["domain"],
                            "name": spec["name"],
                            "roundtrip_seconds": time.monotonic() - started,
                            "executed": args.analyze,
                            "plan": plan,
                        }
                    )
        finally:
            conn.close()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    print("Wrote", output)
    if isinstance(result, dict) and result.get("connections", {}).get("warning"):
        print("WARNING: connections are at least 80% of max_connections")


if __name__ == "__main__":
    main()
