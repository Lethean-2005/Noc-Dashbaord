"""Preflight staging, then run k6. No production or automatic package installation."""

import argparse
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from performance.safety import load_config, http_session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument(
        "--type", choices=["smoke", "load", "stress", "spike", "soak"], default="smoke"
    )
    args = parser.parse_args()
    config = load_config(args.config)
    with http_session() as session:
        for endpoint in config["endpoints"]:
            response = session.get(
                config["base_url"].rstrip("/") + endpoint["path"],
                timeout=(5, 30),
                allow_redirects=False,
            )
            if response.status_code != 200 or endpoint["marker"] not in response.text:
                raise SystemExit(
                    "Staging preflight failed for " + endpoint["name"] + "; no load started"
                )
    binary = shutil.which("k6")
    if not binary:
        raise SystemExit("k6 is not installed. Install it on the load-generator machine first.")
    folder = Path(__file__).parent.resolve()
    output = (
        folder
        / "results"
        / (
            "k6-"
            + args.type
            + "-"
            + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            + ".json"
        )
    )
    output.parent.mkdir(exist_ok=True)
    env = dict(
        os.environ,
        PERF_CONFIG=str(Path(args.config).resolve()),
        PERF_OUT=str(output),
        TEST_TYPE=args.type,
    )
    result = subprocess.run([binary, "run", str(folder / "k6/dashboard.js")], env=env, check=False)
    print("Summary:", output)
    if output.exists():
        summary = json.loads(output.read_text(encoding="utf-8"))
        print(
            "Completed requests:",
            summary.get("metrics", {}).get("http_reqs", {}).get("values", {}).get("count", 0),
        )
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
