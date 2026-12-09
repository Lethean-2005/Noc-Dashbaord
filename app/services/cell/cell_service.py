"""Shared card/drilldown classification over one consistent cached snapshot."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from flask import current_app
from app.cell_kpis import (
    KPIS,
    KPI_BY_KEY,
    TIME_RANGES,
    TIME_RANGE_MINUTES,
    VENDORS,
    FILTER_SELECTION_LIMIT,
    CELL_HISTORY_DAYS,
)
from app.services.cell.cell_filter_service import get_options
from app.repositories.cell.cell_cache_repository import read_snapshots
from app.services.cell.cell_time_range import resolve_window


def measurement_status(row, kpi):
    return "Invalid" if kpi.key in row.get("invalid", []) else kpi.status(row[kpi.key])


def get_page(
    vendor="",
    search="",
    metric="prb",
    status="Poor",
    *,
    include_details=True,
    include_cards=True,
    include_table_rows=True,
    time_range="",
    time_from="",
    time_to="",
    sites=(),
    cells=(),
    options_kind=None,
    options_search="",
    options_offset=0,
):
    now = datetime.now(ZoneInfo("Asia/Phnom_Penh"))
    window_start = window_end = None
    if time_range == "custom":
        window_start, window_end = resolve_window(time_from, time_to, now)
    elif time_range:
        if time_range not in TIME_RANGE_MINUTES:
            raise ValueError("Unknown cell time range")
        window_end = now
        window_start = window_end - timedelta(minutes=TIME_RANGE_MINUTES[time_range])
    vendors = tuple(v for v in ([vendor] if isinstance(vendor, str) else vendor) if v)
    selected_sites = tuple(dict.fromkeys(sites))
    selected_cells = tuple(dict.fromkeys(cells))
    vendor_set, site_set, cell_set = set(vendors), set(selected_sites), set(selected_cells)
    start_hour = window_start.strftime("%Y-%m-%d %H:%M:%S") if window_start else None
    end_hour = min(window_end, now).strftime("%Y-%m-%d %H:%M:%S") if window_end else None
    if options_kind is not None:
        return get_options(
            options_kind,
            vendors=vendors,
            sites=selected_sites,
            search=options_search,
            offset=options_offset,
            start_hour=start_hour,
            end_hour=end_hour,
        )
    snapshot, previous = read_snapshots(
        include_previous=include_cards,
        start_hour=start_hour,
        end_hour=end_hour,
    )
    search_key = search.casefold()
    kpi = KPI_BY_KEY[metric]

    def matching(rows):
        return [
            r
            for r in rows
            if (not vendor_set or r["vendor"] in vendor_set)
            and (not site_set or r["site_code"] in site_set)
            and (not cell_set or r["cell_name"] in cell_set)
            and (not search or search_key in (r["cell_name"] + " " + r["site_code"]).casefold())
        ]

    rows = matching(snapshot["rows"]) if snapshot else []
    old = matching(previous["rows"]) if previous else None
    cards = []
    for item in KPIS if include_cards else ():
        counts = {key: 0 for key in ("Poor", "Normal", "No data", "Invalid")}
        for row in rows:
            counts[measurement_status(row, item)] += 1
        delta = (
            counts["Poor"] - sum(measurement_status(r, item) == "Poor" for r in old)
            if old is not None
            else None
        )
        cards.append({"kpi": item, "counts": counts, "delta": delta})
    detail = []
    table_rows = []
    if include_details:
        for row in rows:
            measured_status = measurement_status(row, kpi)
            if status == "All" or measured_status == status:
                detail.append(dict(row, status=measured_status))
        detail.sort(key=lambda r: (r["vendor"], r["cell_name"]))
        table_rows = (
            [
                [
                    r["vendor"],
                    r["site_code"] or "\u2014",
                    r["cell_name"],
                    f"{r[kpi.key]:.2f} {kpi.unit}" if r[kpi.key] is not None else "\u2014",
                    r["status"],
                ]
                for r in detail
            ]
            if include_table_rows and len(detail) > 200
            else []
        )
    stale = False
    cache_stale = False
    if snapshot:
        snapshot["synced_display"] = (
            datetime.fromisoformat(snapshot["synced_at"])
            .astimezone(ZoneInfo("Asia/Phnom_Penh"))
            .strftime("%Y-%m-%d %H:%M:%S")
        )
        measured = datetime.fromisoformat(snapshot["latest_hour"]).replace(
            tzinfo=ZoneInfo("Asia/Phnom_Penh")
        )
        stale = (now - measured).total_seconds() > current_app.config["CELL_SOURCE_MAX_AGE_SECONDS"]
        synced_at = datetime.fromisoformat(snapshot["latest_synced_at"])
        cache_stale = (now - synced_at).total_seconds() > current_app.config[
            "CELL_CACHE_MAX_AGE_SECONDS"
        ]
    return dict(
        snapshot=snapshot,
        historical=bool(snapshot and snapshot["hour"] != snapshot["latest_hour"]),
        vendor_choices=VENDORS,
        selection_limit=FILTER_SELECTION_LIMIT,
        history_days=CELL_HISTORY_DAYS,
        time_range=time_range,
        time_from=time_from
        if time_range == "custom"
        else ("now-" + time_range if time_range else ""),
        time_to=time_to if time_range == "custom" else ("now" if time_range else ""),
        range_args={
            **(
                {"time_range": "custom", "from": time_from, "to": time_to}
                if time_range == "custom"
                else ({"time_range": time_range} if time_range else {})
            ),
            **({"site": list(selected_sites)} if selected_sites else {}),
            **({"cell": list(selected_cells)} if selected_cells else {}),
        },
        time_ranges=TIME_RANGES,
        time_range_label=next(
            (label for key, _, label in TIME_RANGES if key == time_range),
            "Custom range" if time_range == "custom" else "Latest available hour",
        ),
        window_start=window_start.strftime("%Y-%m-%d %H:%M:%S") if window_start else None,
        window_end=window_end.strftime("%Y-%m-%d %H:%M:%S") if window_end else None,
        stale=stale,
        cache_stale=cache_stale,
        cards=cards,
        rows=detail,
        total=len(rows),
        site_count=len({str(row.get("site_code") or "").strip() for row in rows} - {""}),
        kpi=kpi,
        vendor=list(vendors) if len(vendors) > 1 else (vendors[0] if vendors else ""),
        selected_vendors=vendors,
        selected_sites=selected_sites,
        selected_cells=selected_cells,
        search=search,
        status=status,
        table_rows=table_rows,
    )
