# Project audit - 1 December 2026

## Scope

Repository-wide automated checks plus focused review of worker lifecycle and health,
source connection bounds, incident/site/INC-WO notification logic, cache writes,
congestion exclusions, report export/save handling, configuration and browser scripts.
This is not a claim that every line or every production scenario is proven bug-free.
Existing working-tree changes and saved data were preserved. No commit, push, ZIP build,
VM deployment, source record update, real notification or process stop was performed.

## Verified corrections

- Worker health checked only heartbeat and thread liveness, allowing a job blocked for
  hours to appear healthy. Status now adds process_healthy, has_stalled_jobs, stalled_jobs,
  per-job stalled/running_seconds and a runtime budget. Overall healthy is false for
  errors or overdue running jobs, while process_healthy still represents liveness.
  Waiting long-interval jobs are not falsely classified as stalled.
- Startup uses process liveness to accept a newly launched worker that is retrying a
  temporary source failure. A transient failed job does not trigger another worker
  restart. A verified stalled worker is not silently reused during launcher handoff.
  Existing verified graceful-first shutdown and process-identity protection remain.
- PostgreSQL URLs were built by interpolating credentials directly; reserved characters
  in usernames/passwords could be parsed as URL structure. SQLAlchemy URL construction
  now escapes credentials while preserving the public string configuration interface.
  Private credentials were not changed.
- PostgreSQL had no explicit connection or server statement budget. Connections now
  default to a 10-second login budget, five-minute server statement timeout, and TCP
  keepalives. Existing query rollback/cache-preservation logic handles failures. The
  new incident notification queries retain their narrower 30-second statement budget.

## Configuration

New optional keys in .env.example (private .env not edited during this audit):

    DB_CONNECT_TIMEOUT_SECONDS=10
    DB_STATEMENT_TIMEOUT_SECONDS=300
    WORKER_JOB_STALL_MIN_SECONDS=300

A running job becomes overdue after max(the configured minimum, three times its job
interval). This health budget detects stalls; it does not kill threads or automatically
restart jobs while the dashboard remains open. Existing process restart/handoff behavior
still requires verified identity. New settings require restart after deployment.

## Validation

- Initial full suite: 1,014 passed before audit fixes.
- Focused connection, worker and handoff regressions: 59 passed.
- Repository-wide Ruff: passed.
- All 21 application JavaScript syntax checks: passed.
- All 224 application/script/webhook Python files parsed and compiled.
- Services/repositories importing app.routes: zero.
- Live PostgreSQL read-only check: SELECT 1 succeeded; SHOW statement_timeout returned 5min.
- Final full regression suite: **1,030 passed** in 389.96 seconds (6 minutes 29 seconds).
- Audit completed on 2 December 2026; no final test failures remained.

## Notification purpose preserved

The incident flow selects active Site Down category incidents with 3-16 distinct
affected sites and at least one linked INC-WO. Real source parent/site FKs determine
Excel mapping. Sites without WOs remain visible; multiple WOs have separate rows;
unassigned links remain separate. One request per incident is tracked persistently.
The configurable check interval remains 300 seconds. Local automatic delivery stays
disabled. The current bot flow posts an Excel link; thumbnail appearance is controlled
by Teams. HTTP acceptance is not proof of completed flow or Teams delivery.
No production incident IDs or fabricated runtime counts were added. Fixed category,
site limits, protocol identifiers and user-supplied KPI thresholds are business rules,
not test data. Tests legitimately use isolated synthetic records.

## Limits and deployment

The original VM database hang's exact cause is unconfirmed; bounds and truthful health
improve detection/recovery but do not prove it cannot recur. Live VM performance, tenant
permissions, actual Power Automate execution and Microsoft Word/COM behavior need their
own environment validation. The revised Site Down-only mapping has not been sent during
this audit. Production and existing deployment ZIPs do not automatically gain source
changes. Preserve .env and the complete instance folder when applying a future build.
