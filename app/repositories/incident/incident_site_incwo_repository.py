"""Live source eligibility and persistent request ledger for the incident Teams flow."""

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, has_app_context

from app.database.cache import get_cache_conn
from app.database.connection import run_query


class IncidentSiteIncwoRepository:
    def candidates(self):
        incidents = run_query("incident_site_incwo", "eligible_incidents")
        return self._enrich(self._unclaimed(incidents))

    @staticmethod
    def _unclaimed(incidents):
        # Skip costly source enrichment and Excel generation for any prior claim.
        # Pending/uncertain deliveries remain blocked for manual review too.
        # claim() still provides the atomic duplicate-send guard after this read.
        if not incidents or not has_app_context():
            return incidents
        ids = sorted({str(row.get("incident_id") or "").strip() for row in incidents} - {""})
        claimed = set()
        with closing(get_cache_conn()) as conn:
            for start in range(0, len(ids), 400):
                batch = ids[start : start + 400]
                placeholders = ",".join("?" for _ in batch)
                claimed.update(row[0] for row in conn.execute(
                    "SELECT incident_id FROM incident_site_incwo_delivery WHERE incident_id IN ("
                    + placeholders + ")", batch,
                ))
        return [row for row in incidents
                if str(row.get("incident_id") or "").strip() not in claimed]

    def restored_test_candidates(self):
        """Explicit manual test only; automatic delivery never calls this."""
        return [
            row
            for row in self._enrich(run_query("incident_site_incwo", "restored_test_candidate"))
            if row.get("inc_wo_ids")
        ]

    @staticmethod
    def _template_inventory(codes):
        result = {"technology": {}, "vip": {}}
        if (
            not has_app_context()
            or not (Path(current_app.instance_path) / "localstorage.db").exists()
        ):
            return result
        conn = get_cache_conn()
        try:
            tables = {
                row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            for start in range(0, len(codes), 400):
                batch = codes[start : start + 400]
                placeholders = ",".join("?" for _ in batch)
                if "site_technology_cache" in tables:
                    for code, technology in conn.execute(
                        "SELECT site_code,technology FROM site_technology_cache WHERE site_code IN ("
                        + placeholders
                        + ")",
                        batch,
                    ):
                        result["technology"].setdefault(code, set()).add(
                            str(technology or "").lower()
                        )
                if "vip_site_cache" in tables:
                    for code, strategic in conn.execute(
                        "SELECT site_code,site_strategic FROM vip_site_cache WHERE site_code IN ("
                        + placeholders
                        + ")",
                        batch,
                    ):
                        value = str(strategic or "").strip().upper()
                        if value in {"VIP", "VVIP"}:
                            result["vip"][code] = value
            return result
        finally:
            conn.close()

    def _enrich(self, incidents):
        if not incidents:
            return []
        orders = run_query(
            "incident_site_incwo",
            "work_order_sites",
            incident_ids=[row["incident_numeric_id"] for row in incidents],
        )
        codes = sorted({code for row in incidents for code in row["site_codes"]})
        details = run_query("incident_site_incwo", "affected_site_details", site_codes=codes)
        by_incident = {}
        for order in orders:
            by_incident.setdefault(order["incident_numeric_id"], []).append(order)
        names = {}
        details_by_code = {}
        for detail in details:
            code = detail["site_code"]
            details_by_code.setdefault(code, []).append(detail)
            name = str(detail.get("site_name") or "").strip()
            if name:
                names.setdefault(code, set()).add(name)
        inventory = self._template_inventory(codes)
        site_details = {}
        text_fields = (
            "site_name",
            "province",
            "district",
            "commune",
            "site_grade",
            "vip",
            "hub_site",
        )
        for code in codes:
            matches = details_by_code.get(code, [])
            profile = {}
            for field in text_fields:
                profile[field] = " / ".join(
                    sorted(
                        {
                            str(detail[field]).strip()
                            for detail in matches
                            if detail.get(field) is not None and str(detail[field]).strip()
                        }
                    )
                )
            for field in ("longitude", "latitude"):
                values = {
                    str(detail[field]).strip()
                    for detail in matches
                    if detail.get(field) is not None and str(detail[field]).strip()
                }
                # Never pick an arbitrary location when source records disagree.
                profile[field] = next(iter(values)) if len(values) == 1 else None
            if not profile["vip"]:
                profile["vip"] = inventory["vip"].get(code, "")
            site_details[code] = profile
        return [
            dict(
                row,
                work_orders=by_incident.get(row["incident_numeric_id"], []),
                inc_wo_ids=row.get(
                    "inc_wo_ids",
                    sorted(
                        {
                            str(order.get("wo_id") or "").strip()
                            for order in by_incident.get(row["incident_numeric_id"], [])
                            if str(order.get("wo_id") or "").strip()
                        }
                    ),
                ),
                site_details={code: site_details[code] for code in row["site_codes"]},
                services_impacted="/".join(
                    technology.upper()
                    for technology in ("2g", "3g", "4g", "5g")
                    if any(
                        technology in inventory["technology"].get(code, set())
                        for code in row["site_codes"]
                    )
                ),
                site_names={
                    code: " / ".join(sorted(names.get(code, []))) for code in row["site_codes"]
                },
            )
            for row in incidents
        ]

    def claim(self, incident_id, destination):
        conn = get_cache_conn()
        try:
            result = conn.execute(
                "INSERT INTO incident_site_incwo_delivery "
                "(incident_id, destination, state, attempted_at) VALUES (?, ?, 'pending', ?) "
                "ON CONFLICT(incident_id) DO NOTHING",
                (incident_id, destination, datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
            return result.rowcount == 1
        finally:
            conn.close()

    def finish(self, incident_id, state, http_status=None):
        conn = get_cache_conn()
        try:
            conn.execute(
                "UPDATE incident_site_incwo_delivery SET state=?, http_status=? WHERE incident_id=?",
                (state, http_status, incident_id),
            )
            conn.commit()
        finally:
            conn.close()
