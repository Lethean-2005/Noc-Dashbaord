"""Cell data routes for the NOC Dashboard application."""

import csv
import io
from flask import Blueprint, Response, abort, jsonify, render_template, request
from app.cell_kpis import KPI_BY_KEY, VENDORS, TIME_RANGE_MINUTES, FILTER_SELECTION_LIMIT
from app.services.cell.cell_service import get_page

bp = Blueprint("cell", __name__, url_prefix="/cells")


def _page(
    *,
    include_details=True,
    include_table_rows=True,
    options_kind=None,
    options_search="",
    options_offset=0,
):
    vendor = tuple(dict.fromkeys(v for v in request.args.getlist("vendor") if v))
    sites = tuple(dict.fromkeys(v for v in request.args.getlist("site") if v))
    cells = tuple(dict.fromkeys(v for v in request.args.getlist("cell") if v))
    metric = request.args.get("metric", "prb")
    status = request.args.get("status", "Poor")
    time_range = request.args.get("time_range", "")
    if (
        any(v not in VENDORS for v in vendor)
        or len(sites) > FILTER_SELECTION_LIMIT
        or len(cells) > FILTER_SELECTION_LIMIT
        or any(len(v) > 255 for v in (*sites, *cells))
        or metric not in KPI_BY_KEY
        or status not in ("Poor", "Normal", "No data", "Invalid", "All")
        or (time_range and time_range not in (*TIME_RANGE_MINUTES, "custom"))
    ):
        abort(400)
    try:
        return get_page(
            vendor,
            request.args.get("q", "").strip()[:120],
            metric,
            status,
            include_details=include_details,
            include_cards=not include_details and options_kind is None,
            include_table_rows=include_table_rows,
            sites=sites,
            cells=cells,
            options_kind=options_kind,
            options_search=options_search,
            options_offset=options_offset,
            time_range=time_range,
            time_from=request.args.get("from", "").strip()[:64],
            time_to=request.args.get("to", "").strip()[:64],
        )
    except ValueError:
        abort(400)


@bp.get("", strict_slashes=False)
def index():
    return render_template(
        "cell/index.html", page_endpoint="cell.index", **_page(include_details=False)
    )


@bp.get("/drilldown", strict_slashes=False)
def drilldown():
    return render_template("cell/drilldown.html", page_endpoint="cell.drilldown", **_page())


@bp.get("/export.csv")
def export():
    page = _page(include_table_rows=False)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "Measured hour (Asia/Phnom_Penh)",
            "Vendor",
            "Cell",
            "Site code",
            page["kpi"].label,
            "Unit",
            "Status",
        ]
    )
    for row in page["rows"]:
        # Neutralize spreadsheet formulas in source-controlled names.
        def safe(value):
            return (
                "'" + value
                if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r"))
                else value
            )

        writer.writerow(
            [
                page["snapshot"]["hour"],
                row["vendor"],
                safe(row["cell_name"]),
                safe(row["site_code"]),
                row[page["kpi"].key],
                page["kpi"].unit,
                row["status"],
            ]
        )
    return Response(
        "﻿" + output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="cell-performance.csv"',
            "Cache-Control": "no-store",
        },
    )


@bp.get("/filter-options")
def filter_options():
    kind = request.args.get("kind", "")
    if kind not in ("site", "cell"):
        abort(400)
    try:
        offset = int(request.args.get("offset", "0"))
    except ValueError:
        abort(400)
    if offset < 0 or offset > 1000000:
        abort(400)
    result = _page(
        include_details=False,
        options_kind=kind,
        options_search=request.args.get("search", "").strip()[:120],
        options_offset=offset,
    )
    response = jsonify(result)
    response.headers["Cache-Control"] = "no-store"
    return response
