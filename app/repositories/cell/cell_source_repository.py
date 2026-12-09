"""Source selection and hourly cell measurements."""

from app.cell_kpis import VENDORS
from app.database.clickhouse import query_cells
from app.database.sql_loader import load_queries


def fetch_snapshot():
    queries = load_queries("cell_kpis")
    hours = {vendor: set() for vendor in VENDORS}
    for vendor in VENDORS:
        for row in query_cells(queries["hours_" + vendor.lower()]):
            if row["vendor"] == vendor:
                hours[vendor].add(row["hour"])
    common = set.intersection(*hours.values())
    if not common:
        raise RuntimeError("No shared completed hour across all three vendors")
    hour = max(common)
    rows = []
    for vendor in VENDORS:
        rows.extend(query_cells(queries["cells_" + vendor.lower()], {"hour": hour}))
    if {row["vendor"] for row in rows} != set(VENDORS):
        raise RuntimeError("Incomplete vendor snapshot; previous snapshot preserved")
    return hour, rows
