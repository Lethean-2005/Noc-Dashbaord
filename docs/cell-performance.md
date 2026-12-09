# Cell Performance

Open `/cells` or select **Cell Performance** in the sidebar. The eight cards follow the supplied Grafana layout and threshold rules. The overview contains cards only. Click a card to open `/cells/drilldown?metric=...` and see its poor cells, filter by vendor or cell/site code, and export every matching row as CSV. Large drilldowns use virtual scrolling: every matching record remains available, while only nearby rows are rendered. CSV includes all matching records. Counts are distinct vendor/cell pairs, with no 45-cell limit or Top-N cap.

## Source and refresh

Configure CLICKHOUSE_ENABLED=true, CLICKHOUSE_HOST, CLICKHOUSE_PORT (HTTP default 8123), CLICKHOUSE_USER and CLICKHOUSE_PASSWORD in the private .env. Use CLICKHOUSE_SECURE=true for an HTTPS endpoint. Restart the dedicated worker after configuration. Its `cell-kpi-sync` job refreshes every CELL_SYNC_INTERVAL_SECONDS (default 300). Web requests only read localstorage.db; no source query runs on page load. Source access uses readonly=1 and bounded query execution.

The newest shared completed hour across Huawei, Nokia and ZTE within the last 48 hours is selected. An ended clock hour does not guarantee that upstream counters have all arrived; each refresh replaces that snapshot atomically. Missing vendors, duplicate identities, source errors and malformed responses preserve the previous snapshot. Freshness warnings use the newest saved snapshot, so choosing an older historical hour does not itself imply delayed source data.

Snapshots are compressed in the additive cell_kpi_snapshots table in instance/localstorage.db. Up to nine days of hourly snapshots are retained for an exact same-hour comparison seven days earlier. Comparisons remain unavailable when that snapshot does not exist. Disk use depends on cell count and compressibility. Existing cache tables and saved reports remain unchanged.

## Definitions

Rules: PRB >80%, DL throughput <3 Mbps, UL throughput <2 Mbps, CSSR <98%, E-RAB drop >=2%, RRC setup <98%, E-RAB setup <98%, availability <98% are Poor. Comparisons use unrounded measurements. Missing denominators yield No data. Negative values, non-finite results and rate values above 100% are Invalid, never Normal. These are the user's existing Grafana rules, not a claim of universal vendor-approved targets.

The hourly formulas in app/database/queries/cell_kpis.sql follow the supplied Grafana SQL. Nokia PRB uses MAX(M8011C37)/10. Nokia CSSR follows that panel's denominator (without M8013C93); its separate RRC KPI includes M8013C93. ZTE availability divides hourly duration counters by 3600. Validate changed source granularity with the KPI owner before changing these formulas.

Max RRC Connected UE and Total Data Volume are monitoring-only metrics and are not included among the eight poor-performance cards. No alert delivery is added by this page.


## Freshness warnings

`CELL_SOURCE_MAX_AGE_SECONDS` defaults to 10800 (three hours), preserving the existing source-delay rule. `CELL_CACHE_MAX_AGE_SECONDS` defaults to two configured refresh intervals plus one minute, with a ten-minute minimum. **Cache refresh overdue** means the last successful local refresh is too old; it is independent of **Delayed source data**. A live worker heartbeat does not guarantee that a source query succeeded: inspect `has_job_errors` and each job's `last_error`/`last_success_at`.

The header search now searches the actual eight KPI cards on the overview, and submits a cell/site-code search on Enter in the drilldown. Filtering and export still include all matching cached cells.

## Request performance

Drilldowns and CSV exports skip unused overview summaries and previous-week decoding.
CSV skips browser-only table arrays. All matching rows and existing thresholds remain
unchanged. See performance-review-2026-12-03.md for isolated 44,000-cell measurements
and their production-validation limits.

## Time range selector

Quick ranges include Last 5 minutes, Last 15 minutes, Last 30 minutes, Last 1 hour,
Last 3 hours, Last 6 hours, Last 12 hours, Last 24 hours and Last 2 days.
The picker also supports validated custom From/To values in Cambodia time. Selecting an option applies it immediately and
preserves vendor, search, KPI and status. Refresh, drilldown, status tabs, back links
and CSV preserve the selected range. Reset returns to the latest available hour.

Ranges compare the cached measured-hour timestamp against the current Cambodia
start/end times, using bound SQLite parameters. Cards and CSV show the newest cached
hour within the range; they do not average the range or list every historical hour.
No ClickHouse source writes or live page-load queries are added. Hours that the worker
never cached are unavailable: this selector does not backfill historical measurements.
The source is hourly, so Last 30 minutes can legitimately be empty, especially when
source data is delayed. Empty ranges display no measurements instead of falling back
to an older hour. The exact window and hourly coverage are shown above the cards.


## Follow-up verification - 7 December 2026

Hour discovery now explicitly converts collecttime to Asia/Phnom_Penh before
formatting the hour and uses the same timezone for the ended-hour boundary.
Measurement queries already interpret the selected hour in that timezone.
A lightweight read-only query verified the expression against ClickHouse:
01:30 UTC becomes 08:00 Cambodia. The connected server currently reports
Asia/Phnom_Penh, so this removes a dependency on server settings; it is not
proof that existing displayed measurements were wrong.

Snapshot JSON validation and compression now finish before opening the shared
SQLite connection. Same-hour snapshots remain upserts: changed counters for
12:00 replace that hour's prior values. Invalid JSON values preserve the cache.
No new performance improvement is claimed without a before/after benchmark.

60 cell/browser, VIP, live-dashboard and sync-failure regressions passed;
project-wide Python lint passed. The full source table queries were not repeated
against production during this check. No production worker was restarted.

Verify after deployment: worker uses the configured source interval (300 seconds by default);
cache refreshed time advances; reloading Cells shows the saved snapshot; vendor
source hours agree. Cells chooses the newest shared ended hour, not separate
latest hours by vendor. The time selector filters hour timestamps, not raw
sub-hour measurements, and does not backfill missing history. Open Cells pages
need refresh. None of these checks certify upstream counter completeness or
vendor counter definitions independently of the supplied Grafana formulas.


## Deployment worker guard - 7 December 2026

The launcher checks enabled Cells and 3-16-site incident job registration before
reusing a worker for the same project. A healthy heartbeat with a missing job,
different interval, or an optional job still running after its setting was
disabled now produces an explicit restart-required error. No duplicate worker
is started, and this configuration check sends no notifications or queries.
The user must stop that worker, wait for shutdown and relaunch to read .env.
This guard does not certify ClickHouse connectivity: a successful cell sync and
saved snapshot on the VM still need confirmation after deployment.


## Cells cleanup and verification - 8 December 2026

Vendor, Site code and Cell support exact multi-select filters. Options are searched
and paged from the selected local snapshot. All means no restriction, rather than
only the currently loaded option page. Vendor changes clear site/cell selections;
site changes clear cell selections. Card, drilldown, status and CSV links preserve
these selections. Numeric transport limits are shared by the server and browser;
vendor choices are supplied by the existing Python vendor definitions.

Dropdown lookup rules now live in cell_filter_service.py. The repository retains
at most two immutable identity indexes keyed by snapshot payload. Every lookup
reads the current snapshot revision. Changed measurements for the same hour are
visible on the next request; there is no extra time-based freshness delay. Only
vendor/site/cell identities are retained in this index, not an additional full
copy of the KPI measurements.

Historical selections show Historical measurement. Source-delay and cache-overdue
checks use the newest saved snapshot, while the selected snapshot's own cached
timestamp remains visible. KPI formulas, thresholds and worker timing did not
change during this cleanup.

Browser requests cancel superseded searches and bound both response headers and
body reads. Failed, malformed or timed-out responses offer Retry without clearing
selections. Calendar text validation rejects impossible dates locally instead of
navigating to a server error. The current range and calendar style are preserved.

Verification: 114 Cells/worker regressions passed, followed by three browser tests
including stalled bodies, malformed pagination and recovery. Lint, JavaScript
syntax and whitespace checks passed. A five-lookup sequential read-only sample
returned identical options: median 186.168 ms before and 8.391 ms afterward.
The first lookup after the change took 293.552 ms to build the index. These are
local service measurements, not an HTTP load test or production performance SLA.
No source data, environment configuration, production worker or deployment archive
was changed. No graph was added.


## Drilldown column order

The existing appearance is retained. The Cells drilldown displays Vendor, Site code,
Cell, Measured value and Status in that order, including virtual scrolling.
The CSV export keeps its existing column order for compatibility.
