"""Atomic cell snapshots; no modifications to existing dashboard cache tables."""

import json
import zlib
from datetime import datetime, timezone
from contextlib import closing
from functools import lru_cache
from app.cell_kpis import CELL_HISTORY_DAYS
from app.database.cache import get_cache_conn


def ensure_schema(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cell_kpi_snapshots (hour TEXT PRIMARY KEY, synced_at TEXT NOT NULL, payload TEXT NOT NULL)"
    )


def save_snapshot(hour, rows):
    # Finish CPU work and reject invalid JSON before opening the shared cache.
    payload = zlib.compress(
        json.dumps(rows, allow_nan=False, separators=(",", ":")).encode(), level=6
    )
    with closing(get_cache_conn()) as conn:
        ensure_schema(conn)
        with conn:
            conn.execute(
                "INSERT INTO cell_kpi_snapshots VALUES (?, ?, ?) ON CONFLICT(hour) DO UPDATE SET synced_at=excluded.synced_at, payload=excluded.payload",
                (
                    hour,
                    datetime.now(timezone.utc).isoformat(),
                    payload,
                ),
            )
            # Keep nine days for an exact same-hour comparison seven days earlier.
            conn.execute(
                "DELETE FROM cell_kpi_snapshots WHERE hour < datetime(?, ?)",
                (hour, f"-{CELL_HISTORY_DAYS} days"),
            )


def read_snapshots(*, include_previous=True, start_hour=None, end_hour=None):
    with closing(get_cache_conn()) as conn:
        # An unconfigured installation must still render an honest empty page.
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cell_kpi_snapshots'"
        ).fetchone():
            return None, None
        conn.execute("BEGIN")
        metadata = conn.execute(
            "SELECT hour,synced_at FROM cell_kpi_snapshots ORDER BY hour DESC LIMIT 1"
        ).fetchone()
        latest = _window_row(conn, start_hour, end_hour)
        if not latest:
            return None, None
        previous = (
            conn.execute(
                "SELECT hour,synced_at,payload FROM cell_kpi_snapshots WHERE hour=datetime(?, '-7 days')",
                (latest["hour"],),
            ).fetchone()
            if include_previous
            else None
        )

        def unpack(row):
            return (
                {
                    "hour": row["hour"],
                    "synced_at": row["synced_at"],
                    "rows": json.loads(
                        zlib.decompress(row["payload"])
                        if isinstance(row["payload"], bytes)
                        else row["payload"]
                    ),
                }
                if row
                else None
            )

        selected = unpack(latest)
        selected["latest_hour"] = metadata["hour"]
        selected["latest_synced_at"] = metadata["synced_at"]
        return selected, unpack(previous)


def _window_row(conn, start_hour, end_hour):
    conditions, parameters = [], []
    if start_hour is not None:
        conditions.append("hour >= ?")
        parameters.append(start_hour)
    if end_hour is not None:
        conditions.append("hour <= ?")
        parameters.append(end_hour)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    return conn.execute(
        "SELECT hour,synced_at,payload FROM cell_kpi_snapshots"
        + where
        + " ORDER BY hour DESC LIMIT 1",
        parameters,
    ).fetchone()


@lru_cache(maxsize=2)
def _option_identities(payload):
    # Immutable identities only, bounded to two payload revisions. No TTL can hide a refresh.
    rows = json.loads(zlib.decompress(payload) if isinstance(payload, bytes) else payload)
    return tuple((row["vendor"], str(row["site_code"] or ""), row["cell_name"]) for row in rows)


def read_option_snapshot(*, start_hour=None, end_hour=None):
    """Read current revision on every request; decode identities only when payload changes."""
    with closing(get_cache_conn()) as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cell_kpi_snapshots'"
        ).fetchone():
            return None
        row = _window_row(conn, start_hour, end_hour)
        if row is None:
            return None
        return {
            "hour": row["hour"],
            "synced_at": row["synced_at"],
            "rows": _option_identities(row["payload"]),
        }
