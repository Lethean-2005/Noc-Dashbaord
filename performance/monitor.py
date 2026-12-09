"""Run on the staging server for CPU/RSS, or on the generator for DB-only metrics."""

import argparse
import json
import time
from performance.safety import load_config, postgres_connect
from performance.database import connection_snapshot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--seconds", type=int, default=3600)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--pid", type=int, action="append", default=[])
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    config = load_config(args.config)
    if args.seconds < 1 or args.interval <= 0:
        raise ValueError("Positive monitoring times required")
    try:
        import psutil
    except ImportError:
        psutil = None
    processes = {pid: psutil.Process(pid) for pid in args.pid} if psutil else {}
    conn = postgres_connect(config)
    start = time.monotonic()
    try:
        with open(args.output, "x", encoding="utf-8") as output:
            while time.monotonic() - start < args.seconds:
                row = {"timestamp": time.time(), "database": connection_snapshot(conn)}
                if psutil:
                    row.update(
                        cpu_percent=psutil.cpu_percent(),
                        available_memory_bytes=psutil.virtual_memory().available,
                    )
                    row["processes"] = {}
                    for pid, process in processes.items():
                        try:
                            row["processes"][pid] = {
                                "rss_bytes": process.memory_info().rss,
                                "cpu_percent": process.cpu_percent(),
                            }
                        except psutil.Error:
                            row["processes"][pid] = {"exited": True}
                else:
                    row["host_metrics"] = (
                        "Install psutil on the staging monitoring machine, or use OS commands."
                    )
                output.write(json.dumps(row) + "\n")
                output.flush()
                if row["database"]["warning"]:
                    print("WARNING: DB connections >= 80% of max_connections")
                time.sleep(args.interval)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
