"""One webhook request per qualifying active incident; acceptance is not Teams delivery."""

import base64
import re
import hashlib
import json
from urllib.parse import urlsplit
from datetime import datetime, timezone

import urllib3
from flask import current_app

from app.repositories.incident.incident_site_incwo_repository import IncidentSiteIncwoRepository
from app.services.notification_policy import notifications_enabled
from app.services.incident.incident_site_incwo_excel import build_excel
from app.services.incident.incident_site_incwo_mapping import map_work_orders
from app.services.incident.incident_site_incwo_message import (
    affected_hub_codes, build_message, restoration_ready,
)
from app.utils.logger import get_logger
from webhook.common import _pool

logger = get_logger(__name__)


def _build_payload(row, *, restored_test=False):
    if row.get("incident_category") != "site_down":
        return None
    incident = str(row.get("incident_id") or "").strip()
    sites = sorted(
        {str(x).strip() for x in (row.get("site_codes") or []) if x is not None and str(x).strip()}
    )
    orders = sorted(
        {str(x).strip() for x in (row.get("inc_wo_ids") or []) if x is not None and str(x).strip()}
    )
    allowed = {"resolved", "closed"} if restored_test else {"new", "in_progress"}
    if not incident or row.get("incident_status") not in allowed:
        return None
    if restored_test and not restoration_ready(row):
        return None
    if not restored_test and (
        row.get("cleared_alarm_received") is True or row.get("restored_at") is not None
    ):
        return None
    if not 3 <= len(sites) <= 16 or not orders:
        return None
    if row.get("affected_site_count") != len(sites):
        raise ValueError("Affected-site count does not match distinct source sites")
    site_rows, other_orders = map_work_orders(
        sites, orders, row.get("work_orders"), row.get("site_names"), row.get("site_details")
    )
    hub_codes = affected_hub_codes(row, sites)
    text = build_message(row, sites, orders, restored_test=restored_test)
    return {
        "incident_id": incident,
        "text": text,
        "message_kind": "restored_test" if restored_test else "down",
        "incident_category": "site_down",
        "affected_site_count": len(sites),
        "inc_wo_ids": orders,
        "inc_wo_count": len(orders),
        "site_codes": sites,
        "hub_site_code": hub_codes[0] if hub_codes else "",
        "hub_site_codes": hub_codes,
        "site_work_orders": site_rows,
        "other_linked_inc_wos": other_orders,
        "excel_file_name": "IncidentSites_"
        + (re.sub(r"[^A-Za-z0-9_-]", "_", incident)[:100])
        + ".xlsx",
        "excel_base64": base64.b64encode(
            build_excel(incident, sites, orders, site_rows, other_orders)
        ).decode("ascii"),
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": {
                    "type": "AdaptiveCard",
                    "version": "1.2",
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                    "body": [
                        {"type": "TextBlock", "text": re.sub(r"<[^>]+>", " ", text), "wrap": True}
                    ],
                },
            }
        ],
    }


def build_payload(row):
    return _build_payload(row)


def build_restored_test_payload(row):
    payload = _build_payload(row, restored_test=True)
    if payload is None:
        return None
    actual = payload["incident_id"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    payload.update(
        incident_id=f"TEST-RESTORED-{actual}-{stamp}",
        source_incident_id=actual,
        is_test=True,
        excel_file_name=f"TEST_Restored_IncidentSites_{re.sub(r'[^A-Za-z0-9_-]', '_', actual)}_{stamp}.xlsx",
    )
    # Keep the worksheet reference clearly marked as a test while retaining actual IDs in rows.
    payload["excel_base64"] = base64.b64encode(
        build_excel(
            "TEST RESTORED - " + actual,
            payload["site_codes"],
            payload["inc_wo_ids"],
            payload["site_work_orders"],
            payload["other_linked_inc_wos"],
        )
    ).decode("ascii")
    return payload


def post_payload(url, payload):
    # Never retry or follow redirects: a timeout can occur after remote acceptance.
    return _pool().request(
        "POST",
        url,
        body=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        timeout=urllib3.Timeout(connect=5, read=25, total=30),
        retries=False,
        redirect=False,
    )


def check_and_send(repository=None, post=None):
    cfg = current_app.config
    if not notifications_enabled() or not cfg.get("INCIDENT_SITE_INCWO_ENABLED"):
        return 0
    url = cfg.get("INCIDENT_SITE_INCWO_WEBHOOK_URL", "").strip()
    if not url:
        return 0
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Incident webhook must be a valid HTTPS endpoint")
    repository = repository or IncidentSiteIncwoRepository()
    post = post or post_payload
    destination = hashlib.sha256(url.encode()).hexdigest()
    accepted = 0
    failures = 0
    for row in repository.candidates():
        payload = build_payload(row)
        if payload is None or not repository.claim(payload["incident_id"], destination):
            continue
        incident = payload["incident_id"]
        try:
            response = post(url, payload)
        except Exception:
            # Exceptions can contain the secret signed URL; never log their text.
            repository.finish(incident, "review_required")
            logger.warning(
                "Incident INC-WO webhook outcome unknown for %s; review flow history", incident
            )
            failures += 1
            continue
        status = response.status
        if 200 <= status < 300:
            repository.finish(incident, "accepted", status)
            accepted += 1
            logger.info(
                "Incident INC-WO webhook accepted for %s (HTTP %s); Teams delivery is flow-managed",
                incident,
                status,
            )
        else:
            repository.finish(incident, "review_required", status)
            logger.warning(
                "Incident INC-WO webhook returned HTTP %s for %s; review before retry",
                status,
                incident,
            )
            failures += 1
    if failures:
        raise RuntimeError(f"{failures} incident webhook request(s) require delivery review")
    return accepted
