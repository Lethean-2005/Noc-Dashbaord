"""Fresh live card counts from local caches only; no source queries or chart work."""

from app.repositories.dashboard.badge_cache_repository import (
    BadgeCacheRepository,
    badge_read_snapshot,
)
from app.services.alarm.alarm_service import AlarmService
from app.services.incident.incident_service import IncidentService
from app.services.incwo.incwo_service import IncWoService
from app.services.mentor.mentor_site_service import MentorSiteService
from app.services.ran.ran_main_ac_alarm_service import RanMainAcAlarmService
from app.services.ran.ran_site_down_service import RanSiteDownService
from app.services.ran.ran_tech_down_service import RanTechDownService
from app.services.ran.ran_voltage_service import RanVoltageService
from app.services.vip.vip_alarm_service import VipAlarmService


def live_badge_context():
    with badge_read_snapshot():
        return _live_badge_context()


def _live_badge_context():
    # Request-local instances avoid carrying 15-second memoized counts across syncs.
    counts = BadgeCacheRepository()
    alarm = AlarmService(cache_repository=counts)
    incident = IncidentService(status_cache_repository=counts)
    incwo = IncWoService(status_cache_repository=counts, all_resolved_cache_repository=counts)
    shared = dict(ape_alarm_cache_repository=counts, site_cache_repository=counts)
    ran = dict(shared, site_technology_cache_repository=counts)
    incident_rows = incident.get_incident_status_rows()
    return dict(
        isp_pop_counts=alarm.get_isp_pop_counts(),
        eze_counts=alarm.get_eze_counts(),
        tct_counts=alarm.get_tct_counts(),
        incident_counts=incident.get_incident_counts(rows=incident_rows),
        incwo_counts=incwo.get_incwo_counts(),
        incwo_all_resolved_count=incwo.get_all_resolved_count(),
        vip_site_counts=VipAlarmService(
            cache_repository=counts, site_cache_repository=counts
        ).get_counts(),
        mentor_site_counts=MentorSiteService(**shared).get_counts(),
        ran_main_ac_alarm_counts=RanMainAcAlarmService(**shared).get_counts(),
        ran_site_down_counts=RanSiteDownService(**ran).get_counts(),
        ran_tech_down_counts=RanTechDownService(**ran).get_counts(),
        ran_voltage_counts=RanVoltageService(**shared).get_counts(),
    )
