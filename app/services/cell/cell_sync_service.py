"""Validate a complete source response before replacing the hourly snapshot."""

import math
from app.cell_kpis import KPIS, VENDORS
from app.repositories.cell.cell_cache_repository import save_snapshot
from app.repositories.cell.cell_source_repository import fetch_snapshot


def sync_cells():
    hour, rows = fetch_snapshot()
    normalized = []
    seen = set()
    for row in rows:
        identity = (row["vendor"], row["cell_name"])
        if identity in seen or identity[0] not in VENDORS or not identity[1]:
            raise ValueError("Duplicate or invalid cell identity; previous snapshot preserved")
        seen.add(identity)
        item = {key: row[key] for key in ("vendor", "cell_name", "site_code")}
        item["invalid"] = []
        for kpi in KPIS:
            value = row[kpi.key]
            if value is not None:
                value = float(value)
                if not math.isfinite(value):
                    item["invalid"].append(kpi.key)
                    value = None
            item[kpi.key] = value
        normalized.append(item)
    if not normalized or {r["vendor"] for r in normalized} != set(VENDORS):
        raise ValueError("Empty or incomplete snapshot; previous snapshot preserved")
    save_snapshot(hour, normalized)
    return len(normalized)
