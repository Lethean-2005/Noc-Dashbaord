"""Search and page distinct inventory identities within the chosen cached hour."""

from app.cell_kpis import FILTER_OPTION_PAGE_SIZE
from app.repositories.cell.cell_cache_repository import read_option_snapshot


def get_options(kind, *, vendors=(), sites=(), search="", offset=0, start_hour=None, end_hour=None):
    if kind not in ("site", "cell") or offset < 0:
        raise ValueError("Invalid filter options request")
    snapshot = read_option_snapshot(start_hour=start_hour, end_hour=end_hour)
    vendor_set, site_set = set(vendors), set(sites)
    query = search.casefold()
    values = set()
    for vendor, site, cell in snapshot["rows"] if snapshot else ():
        if vendor_set and vendor not in vendor_set:
            continue
        if kind == "cell" and site_set and site not in site_set:
            continue
        value = site if kind == "site" else cell
        if value and (not query or query in value.casefold()):
            values.add(value)
    ordered = sorted(values, key=lambda value: (value.casefold(), value))
    end = offset + FILTER_OPTION_PAGE_SIZE
    return {
        "values": ordered[offset:end],
        "total": len(ordered),
        "next_offset": end if end < len(ordered) else None,
        "revision": (snapshot["hour"] + "|" + snapshot["synced_at"]) if snapshot else "",
    }
