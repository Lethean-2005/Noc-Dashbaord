"""Per-outage POP impacts, summed once per distinct POP mapping."""

from decimal import Decimal, InvalidOperation


def impact_value(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite() or number < 0 or number != number.to_integral_value():
        return None
    return int(number)


def combine_pop_outages(rows):
    events = {}
    for index, row in enumerate(rows):
        identity = str(row.get("id") or "").strip().casefold()
        key = (
            (
                identity,
                str(row.get("ip_address") or row.get("device_name") or "").casefold(),
                row.get("alarm_name"),
            )
            if identity
            else ("unidentified", index)
        )
        events.setdefault(key, []).append(row)
    combined = []
    for event_rows in events.values():
        pops = {}
        for index, row in enumerate(event_rows):
            code = str(row.get("pop_code") or "").strip().casefold()
            key = (
                ("code", code)
                if code
                else (
                    "name",
                    str(row.get("pop_name") or "").strip().casefold(),
                    str(row.get("pro_owner") or "").casefold(),
                )
            )
            if not code and not row.get("pop_name"):
                key = ("unidentified", index)
            pops.setdefault(key, []).append(row)
        item = dict(event_rows[0])
        for field in ("pop_name", "pop_code", "province", "pro_owner"):
            item[field] = " / ".join(
                sorted(
                    {
                        str(row.get(field) or "").strip()
                        for row in event_rows
                        if str(row.get(field) or "").strip()
                    }
                )
            )
        for field in ("subscriber_impact", "enterprise_impact"):
            values = []
            for records in pops.values():
                distinct = {impact_value(row.get(field)) for row in records}
                # A missing/conflicting value cannot be reported as a complete total.
                values.append(next(iter(distinct)) if len(distinct) == 1 else None)
            item[field] = sum(values) if all(value is not None for value in values) else None
        item["affected_pop_count"] = len(pops)
        combined.append(item)
    return combined


def combine_device_down_outages(rows):
    """Sum NODE mappings per alarm/IP, leaving interface alarms and their order intact."""
    output = []
    nodes = {}
    for index, row in enumerate(rows):
        if str(row.get("alarm_name") or "").strip().upper() not in {"EZE_NODE", "TCT_NODE"}:
            output.append(row)
            continue
        alarm_id = str(row.get("id") or "").strip()
        key = (alarm_id, row.get("ip_address"), row.get("alarm_name")) if alarm_id else (index,)
        if key not in nodes:
            nodes[key] = (len(output), [])
            output.append(None)
        nodes[key][1].append(row)
    for position, records in nodes.values():
        output[position] = combine_pop_outages(records)[0]
    return output
