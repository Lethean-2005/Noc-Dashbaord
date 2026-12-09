"""Cell measurements run only in the dedicated worker."""

from app.services.cell.cell_sync_service import sync_cells
from app.services.scheduler_utils import seconds_until_next_aligned_time, start_singleton_loop

OFFSET_SECONDS = 165


def start(app, interval_seconds):
    start_singleton_loop(
        app,
        sync_cells,
        interval_seconds,
        thread_name="cell-kpi-sync",
        log_message=f"Cell KPI cache sync started (every {interval_seconds}s)",
        first_run_delay=1,
        next_delay_fn=lambda: seconds_until_next_aligned_time(
            interval_seconds, app.config["TIMEZONE"], offset_seconds=OFFSET_SECONDS
        ),
    )
