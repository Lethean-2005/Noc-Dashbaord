# Lightweight local performance review ? 7 December 2026

Load tests were explicitly skipped. No k6 run, concurrent workload, test alarm
insertion or source database performance query was performed in this review.

## Verified change

The live card-count endpoint now uses a read-only, request-local projection
repository for Site/APE/VIP, incident/INC-WO and technology count inputs. It
selects only fields needed by existing count logic and omits unneeded sorting.
Repeated table reads within that one request reuse the projected result. Detail
pages and exports retain their full-row repositories and existing ordering.

No cross-request TTL or extra refresh wait was added. A new browser poll creates
a fresh repository, so successful cache commits are read immediately on that
poll. Alarm-only VIP/Mentor behavior, distinct-site/incident definitions, special
INC-WO overdue exclusions and complete all-WOs-resolved checks are preserved.

## Measurement

Three sequential old/new comparisons used one consistent read-only SQLite
transaction against the existing 114.5 MB local cache. No saved data changed.
The old full-row implementation was used only as a test/reference function.

| Calculation | Median seconds | Individual seconds |
|---|---:|---|
| Original full-row counts | 0.1241 | 0.2724, 0.1198, 0.1241 |
| Narrow request-local counts | 0.0755 | 0.0755, 0.0814, 0.0585 |

Median count-calculation time decreased by 39.2%; all returned counts matched.
This is not HTTP/render time, production concurrency, a load-test result, or an
availability guarantee. Warm caches and local VM scheduling affect these figures.

## Verification and current runtime

132 isolated functional regressions passed, including every projected badge
against full-row reference counts, current cache changes, query reuse, filter
binding, browser updates, worker failures and incident/INC-WO semantics. Python
lint and diff whitespace checks passed.

At inspection the local worker reported healthy, no job errors and no stalled
jobs. It was still running older 240-second schedules. The current code honors
configured intervals, normally 300 seconds for these source jobs and 10 seconds
for IP alarms. Local display polling is configured to five seconds. Restart the
worker and dashboard to apply changes; no processes were restarted by this review.

Five minutes is the source polling interval, not a strict maximum end-to-end
latency. Query duration, failure retries and browser/network delays still apply.
Overall badge polling is separate from chart refresh and open drill-down tables.
Cells measured hour can remain unchanged when upstream data has not advanced.
