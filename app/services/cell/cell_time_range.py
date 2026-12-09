"""Resolve bounded picker expressions in Cambodia time without source queries."""

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from app.cell_kpis import CELL_HISTORY_DAYS

ZONE = ZoneInfo("Asia/Phnom_Penh")


def resolve_time(value, now):
    value = value.strip()
    if value == "now":
        return now
    match = re.fullmatch(r"now-(\d{1,5})([mhd])", value)
    if match:
        amount = int(match[1])
        minutes = amount * {"m": 1, "h": 60, "d": 1440}[match[2]]
        if minutes > CELL_HISTORY_DAYS * 1440:
            raise ValueError("Relative ranges are limited to nine days of cached history.")
        return now - timedelta(minutes=minutes)
    # Absolute inputs are local Cambodia times, never the browser's implicit zone.
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?", value):
        raise ValueError("Use now, now-2d, or YYYY-MM-DD HH:MM:SS.")
    return datetime.fromisoformat(value).replace(tzinfo=ZONE)


def resolve_window(start, end, now):
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", start.strip()):
        start = start.strip() + " 00:00:00"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", end.strip()):
        end = end.strip() + " 23:59:59"
    first, last = resolve_time(start, now), resolve_time(end, now)
    if first >= last:
        raise ValueError("From must be earlier than To.")
    today_end = now.replace(hour=23, minute=59, second=59, microsecond=0)
    if last > now and last != today_end:
        raise ValueError("To cannot be in the future.")
    if last - first > timedelta(days=CELL_HISTORY_DAYS):
        raise ValueError("Choose a range of nine days or less.")
    return first, last
