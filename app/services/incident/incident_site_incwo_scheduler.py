"""Dedicated-worker incident notification check, independent of restoration alerts."""

from app.services.incident.incident_site_incwo_service import check_and_send
from app.services.scheduler_utils import seconds_until_next_aligned_time, start_singleton_loop

OFFSET_SECONDS = 195


def start(app, interval_seconds):
    def delay():
        return seconds_until_next_aligned_time(
            interval_seconds, app.config["TIMEZONE"], offset_seconds=OFFSET_SECONDS
        )

    start_singleton_loop(
        app,
        check_and_send,
        interval_seconds,
        thread_name="incident-site-incwo-alert",
        log_message=f"Incident 3-16 sites with INC-WO check scheduled every {interval_seconds}s",
        first_run_delay=delay(),
        next_delay_fn=delay,
    )
