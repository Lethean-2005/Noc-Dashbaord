"""Map actual INC-WO site references without multiplying orders across incident sites."""

import math


def coordinate(value, limit):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) and -limit <= result <= limit else None


def map_work_orders(sites, orders, work_orders=None, site_names=None, site_details=None):
    site_names = site_names or {}
    site_details = site_details or {}
    known_orders = set(orders)
    if work_orders is None:
        work_orders = [{"wo_id": order, "mapping_missing": True} for order in orders]
    elif {str(row.get("wo_id") or "").strip() for row in work_orders} != known_orders:
        raise ValueError("Work-order links changed during source read; retry with a fresh snapshot")
    matched = {code: [] for code in sites}
    other = []
    seen = {}
    for order in work_orders:
        wo_id = str(order.get("wo_id") or "").strip()
        code = str(order.get("site_code") or "").strip()
        numeric = order.get("site_numeric_id")
        assignment = (code, numeric)
        if wo_id in seen:
            if seen[wo_id] != assignment:
                raise ValueError("One work order has conflicting source site references")
            continue
        seen[wo_id] = assignment
        status = str(order.get("wo_status") or "").strip()
        if code and code in matched:
            matched[code].append({"wo_id": wo_id, "wo_status": status})
        else:
            if order.get("mapping_missing"):
                reason = "Site relationship not provided"
            elif code:
                reason = "Assigned site is outside the affected-site list"
            elif numeric is not None:
                reason = "Assigned site reference could not be resolved"
            else:
                reason = "No site assigned"
            other.append(
                {
                    "wo_id": wo_id,
                    "site_code": code,
                    "site_name": str(order.get("site_name") or ""),
                    "wo_status": status,
                    "reason": reason,
                }
            )
    rows = []
    for code in sites:
        profile = site_details.get(code) or {}
        entries = sorted(matched[code], key=lambda entry: entry["wo_id"])
        if not entries:
            entries = [{"wo_id": "", "wo_status": ""}]
        for entry in entries:
            rows.append(
                {
                    "site_code": code,
                    "site_name": profile.get("site_name") or site_names.get(code, ""),
                    **{
                        field: str(profile.get(field) or "")
                        for field in ("province", "district", "commune", "site_grade", "vip")
                    },
                    "longitude": coordinate(profile.get("longitude"), 180),
                    "latitude": coordinate(profile.get("latitude"), 90),
                    **entry,
                    "mapping": "Matched to site" if entry["wo_id"] else "No linked INC-WO",
                }
            )
    return rows, sorted(other, key=lambda entry: entry["wo_id"])
