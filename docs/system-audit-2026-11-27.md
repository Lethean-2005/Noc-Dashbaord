# System audit - 27 November 2026

## Confirmed fixes

- Worker status previously recorded successful cycles when a cache service returned `None` after a source/write failure. Data sync schedulers now report `CacheSyncError`; successful zero-row results remain successful. Multi-step Site, Incident and Alarm jobs still attempt every independent step. AlarmSyncService keeps its legacy non-strict public result; the worker explicitly uses strict reporting. Existing cache preservation and retry intervals remain unchanged.
- Windows readers can temporarily prevent `os.replace` from replacing the heartbeat or stop-request file. This was reproduced with a real open file handle. Control-file replacement now retries PermissionError up to five attempts, with bounded backoff, preserving atomic writes. The worker process integration test now captures startup output instead of hiding failures.
- A report could become Final between the route's initial read and its database update. The UPDATE now checks Draft status atomically. A rejected concurrent save returns HTTP 409 and preserves the finalized content; deleted reports still return 404.
- Cell source-delay detection previously used a fixed three-hour expression and did not distinguish a failed/stopped refresher. CELL_SOURCE_MAX_AGE_SECONDS retains the existing three-hour default; CELL_CACHE_MAX_AGE_SECONDS separately detects overdue successful cache refreshes. Both are configurable without editing source. Existing KPI formulas, thresholds and count definitions remain unchanged.
- The header search was inactive on Cell pages because the shared search supports only Overall and Custom dashboards. Cell overview search now reads the actual rendered card titles; drilldown search submits the complete cached-data filter. Search results use textContent, and exports retain all matching rows.
- The fullscreen icon queried a title attribute that the current toolbar button does not have. It now matches the existing accessible label and retains the legacy title selector as a fallback.

## Validation

- Repository-wide Ruff checks and syntax checks for all 21 application JavaScript files pass.
- Added regressions cover partial sync failure, empty successful refreshes, preserved worker success timestamps, a real Windows reader/write race, finalized-report concurrent saves, independent Cell freshness warnings, header search and fullscreen icon updates.
- Final full regression run: **966 passed** in 355.56 seconds. The previously intermittent worker process restart test passes with the control-file retry fix.
- Local worker was gracefully restarted after validation to load the corrections.

## Boundaries

Tests use isolated databases and mocked notification delivery. This audit does not change source records, saved reports, private environment files, script files, notification gates, scheduled intervals, Git identity or branches. No commit, push, ZIP build or VM deployment is included. Other installations need a graceful worker/dashboard restart after applying the files. A healthy heartbeat is process liveness; source freshness is represented separately by job errors, success timestamps and cache timestamps.

This is a verified correction of identified defects, not a guarantee that every possible production failure has been eliminated. Live VM load, source availability, Microsoft Word installation and Power Automate execution require checks in their deployment environments.
