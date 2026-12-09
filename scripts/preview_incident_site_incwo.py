"""Read-only preview of qualifying incidents. Never posts or claims deliveries."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from flask import Flask
    from app.config import Config
    from app.extensions import db
    from app.repositories.incident.incident_site_incwo_repository import IncidentSiteIncwoRepository
    from app.services.incident.incident_site_incwo_service import build_payload

    app = Flask("incident_notification_preview")
    app.config.from_object(Config)
    db.init_app(app)
    with app.app_context():
        try:
            rows = IncidentSiteIncwoRepository().candidates()
            preview = [build_payload(row) for row in rows]
            preview = [p for p in preview if p is not None]
            print(
                json.dumps(
                    {
                        "mode": "read-only; no sends",
                        "qualifying_incidents": len(preview),
                        "incidents": [
                            {
                                key: p[key]
                                for key in (
                                    "incident_id",
                                    "incident_category",
                                    "affected_site_count",
                                    "inc_wo_ids",
                                    "site_codes",
                                    "site_work_orders",
                                    "other_linked_inc_wos",
                                )
                            }
                            for p in preview
                        ],
                    },
                    indent=2,
                )
            )
        finally:
            db.session.rollback()


if __name__ == "__main__":
    main()
