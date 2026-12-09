"""Bounded, read-only ClickHouse HTTP access for worker synchronization."""

import json
import requests
from flask import current_app


def query_cells(sql, parameters=None):
    config = current_app.config
    if not config.get("CLICKHOUSE_ENABLED") or not config.get("CLICKHOUSE_HOST"):
        raise RuntimeError("ClickHouse cell synchronization is not configured")
    params = {
        "readonly": 1,
        "max_threads": 2,
        "max_execution_time": 60,
        "max_result_bytes": 67108864,
        "result_overflow_mode": "throw",
    }
    params.update({"param_" + key: value for key, value in (parameters or {}).items()})
    scheme = "https" if config.get("CLICKHOUSE_SECURE") else "http"
    url = f"{scheme}://{config['CLICKHOUSE_HOST']}:{config['CLICKHOUSE_PORT']}/"
    try:
        response = requests.post(
            url,
            params=params,
            data=sql.encode("utf-8"),
            auth=(config["CLICKHOUSE_USER"], config["CLICKHOUSE_PASSWORD"]),
            timeout=(8, 90),
        )
        response.raise_for_status()
        return [json.loads(line) for line in response.text.splitlines() if line.strip()]
    except (requests.RequestException, ValueError) as exc:
        # Do not expose server responses, credentials or query parameters in logs/UI.
        raise RuntimeError("ClickHouse cell query failed; previous snapshot preserved") from exc
