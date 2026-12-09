"""Read only count inputs, memoized within one request-local repository instance."""

from contextlib import contextmanager
from flask import has_request_context
from app.database.cache import cache_conn_scope

_COLUMNS = {
    "isp_pop_alarm_cache": ("alarm", "pop_name", "pop_code"),
    "eze_alarm_cache": (
        "alarm",
        "alarm_name",
        "pop_name",
        "pop_code",
        "pro_owner",
        "device_name",
        "ip_address",
        "interface",
    ),
    "tct_alarm_cache": (
        "alarm",
        "alarm_name",
        "pop_name",
        "pop_code",
        "pro_owner",
        "device_name",
        "ip_address",
        "interface",
    ),
    "site_cache": ("standard_code", "hub_site", "site_grade"),
    "ape_alarm": ("site_code", "event_name", "additional_info"),
    "vip_alarm": ("site_code", "event_name", "additional_info"),
    "site_technology_cache": ("site_code", "technology"),
    "incident_by_status": ("incident_id", "incident_status", "category", "overdue"),
    "inc_wo_by_status": (
        "wo_status",
        "incident_status",
        "incident_category",
        "overdue",
        "support_level",
    ),
    "inc_wo_all_resolved": (
        "all_wo_is_resolved",
        "incident_numeric_id",
        "wo_count",
        "resolved_wo_count",
        "incident_status",
    ),
}


class BadgeCacheRepository:
    """Use only with count methods, never with detail/table/export services.

    Each live-count request creates a fresh instance. There is no cross-request
    TTL: a committed cache change is available on the very next browser poll.
    All columns and table names are internal literals; filter values are bound.
    """

    def __init__(self):
        self._rows = {}

    def fetch_columns(self, table, columns):
        if table not in _COLUMNS or not set(columns) <= set(_COLUMNS[table]):
            raise ValueError("Unknown dashboard badge cache columns")
        rows = self._fetch(table)
        if tuple(columns) == _COLUMNS[table]:
            return rows
        return [{column: row[column] for column in columns} for row in rows]

    def fetch_all(self, table):
        return self._fetch(table)

    def fetch_where(self, table, where_clause, params):
        return self._fetch(table, where_clause, params)

    def _fetch(self, table, where_clause="", params=()):
        if table not in _COLUMNS:
            raise ValueError("Unknown dashboard badge cache table")
        key = (table, where_clause, tuple(params))
        if key not in self._rows:
            columns = ", ".join(_COLUMNS[table])
            # where_clause is an internal service fragment, as in BaseCacheRepository.
            where = " WHERE " + where_clause if where_clause else ""
            with cache_conn_scope() as conn:
                rows = conn.execute(
                    "SELECT " + columns + " FROM " + table + where, params
                ).fetchall()
            self._rows[key] = [dict(row) for row in rows]
        return self._rows[key]


@contextmanager
def badge_read_snapshot():
    """One request-scoped WAL read snapshot; never hold it across browser polls."""
    if not has_request_context():
        yield
        return
    with cache_conn_scope() as conn:
        own_transaction = not conn.in_transaction
        if own_transaction:
            conn.execute("BEGIN")
        try:
            yield
        finally:
            if own_transaction:
                conn.rollback()
