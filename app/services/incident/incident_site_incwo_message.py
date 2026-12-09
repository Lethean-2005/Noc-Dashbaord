"""Escaped incident messages matching the Site Down alert style, without an age rule."""

from datetime import datetime, timezone
from html import escape
from zoneinfo import ZoneInfo

from app.utils.source_urls import source_url


def source_time(value):
    if not value:
        return None
    try:
        result = (
            value
            if isinstance(value, datetime)
            else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        )
    except (ValueError, TypeError):
        return None
    return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result


def display_time(value):
    parsed = source_time(value)
    return (
        parsed.astimezone(ZoneInfo("Asia/Phnom_Penh")).strftime("%d-%b-%Y %H:%M")
        if parsed
        else "Not recorded"
    )


def restoration_ready(row):
    start, end = source_time(row.get("occurred_at")), source_time(row.get("restored_at"))
    return bool(
        start
        and end
        and start <= end <= datetime.now(timezone.utc)
        and str(row.get("actual_root_cause") or "").strip()
        and str(row.get("resolution") or "").strip()
    )


def affected_hub_codes(row, sites):
    """Only confirmed affected hub sites; retain source codes and leading zeros."""
    details = row.get("site_details") or {}
    return sorted({
        code for code in sites
        if str(details.get(code, {}).get("hub_site") or "").strip().lower()
        in {"hub-mw", "hub-router"}
    })


def build_message(row, sites, orders, *, restored_test=False):
    incident = str(row.get("incident_id") or "")
    ref = escape(incident)
    numeric = row.get("incident_numeric_id")
    if numeric is not None and str(numeric).isdigit():
        ref = (
            '<a href="'
            + escape(source_url(f"incident/form/{numeric}"), quote=True)
            + '">'
            + ref
            + "</a>"
        )
    items = [
        f"Incident/Work Order Ref: {ref}",
        f"Incident/Outage Start: {display_time(row.get('occurred_at'))}",
    ]
    details = row.get("site_details") or {}
    provinces = sorted(
        {str(details.get(code, {}).get("province") or "").strip() for code in sites} - {""}
    )
    hub_codes = affected_hub_codes(row, sites)
    hubs = len(hub_codes)
    vips = sum(
        str(details.get(code, {}).get("vip") or "").strip().lower() in {"vip", "vvip"}
        for code in sites
    )
    if restored_test:
        start, end = source_time(row.get("occurred_at")), source_time(row.get("restored_at"))
        minutes = int((end - start).total_seconds() // 60)
        days, remaining = divmod(minutes, 1440)
        hours, minutes = divmod(remaining, 60)
        items.extend(
            [
                f"Restored: {display_time(row.get('restored_at'))}",
                f"Outage Duration(DD:HH:MM): {days:02d}:{hours:02d}:{minutes:02d}",
            ]
        )
    items.extend(
        [
            f"Number of Sites Impacted: {len(sites)}",
            f"Number of linked INC-WOs: {len(orders)}",
            f"Hub Sites Impacted: {hubs}",
            "Services Impacted: " + escape(str(row.get("services_impacted") or "Not recorded")),
            "Areas Impacted: " + escape(" / ".join(provinces) or "Not recorded"),
            f"VIP/VVIP Impacted: {vips}",
            "Source: " + escape(str(row.get("source") or "Not recorded")),
        ]
    )
    root = (
        row.get("actual_root_cause")
        or row.get("l1_noc_investigation_result")
        or "Pending investigation"
    )
    items.append("Root Cause: " + escape(str(root)))
    if restored_test:
        items.append("Action Recovery: " + escape(str(row.get("resolution") or "Not recorded")))
    else:
        status = str(row.get("incident_status") or "").replace("_", " ").strip().title()
        items.append("Current Status: " + escape(status or "Not recorded"))
    title = (
        f"{len(sites)} Sites Restored - TEST ONLY" if restored_test else f"{len(sites)} Sites Down"
    )
    if hub_codes:
        title += f" ({escape(hub_codes[0])})"
    introduction = (
        "TEST ONLY: This real incident has been restored. This message is for template review."
        if restored_test
        else "Please be informed of the following multi-site outage with linked INC-WO:"
    )
    return (
        f"<b>{title}</b><br><br>Dear All,<br>{introduction}<ul>"
        + "".join(f"<li>{item}</li>" for item in items)
        + "</ul>Best Regards,<br>Work Flow Sitedown-alert"
    )
