# Update process review ? 7 December 2026

The dedicated worker reads source databases and commits local caches. Web requests
read these caches; the Overall Dashboard polls badge counts every ten seconds.
A failed refresh must retain the last successful cache, while a successful empty
result must remove cleared rows. Tests cover this distinction and worker failure
reporting. Each scheduler runs its own work sequentially without overlapping itself.

## Paths checked

| Data | Update path | Display behavior |
| --- | --- | --- |
| IP Ezecom, Telcotech/Cellcard, ISP POP, IT node | MSSQL active alarms ? local alarm caches | Live Overall Dashboard badges; drill-down reads current cache when requested |
| Mentor and RAN | PostgreSQL APE feed ? local APE cache | Mentor uses actual matching alarms; an open incident does not retain a cleared Mentor alarm |
| VIP/VVIP | APE/site classification commit ? immediate local VIP derivation | Classification restricted to VIP/VVIP; periodic fallback remains |
| Incident and INC-WO | PostgreSQL ? operational status caches, then historical caches | Status commits no longer wait behind created/closed chart queries |
| POP/site inventory and lookups | Independent source jobs ? local inventory caches | Inventory synchronization is distinct from active alarm synchronization |
| Congestion history | Separate source history job ? history cache | History includes restored events; active counts retain their existing definitions |
| Cells | ClickHouse counters ? latest shared ended hour ? local snapshot | Cache refresh time differs from measured hour; late upstream counters can keep the same measured hour |

## Changes from this review

Site classification now triggers VIP derivation before technology, vendor, name and
counterparty lookup queries. Incident/INC-WO status and VIP incident status run before
historical charts. All existing steps still run and partial failures are still reported.
Worker startup validates effective intervals for the complete plan before starting
threads, avoiding a partially started worker if a refresh limit is invalid.

The earlier four-minute cache cap and shorter chart refresh delay remain in place.
Notification schedules, eligibility, deduplication and saved data are unchanged.

## Runtime observations and limits

The inspected running worker (PID 28304) still reported 300-second source intervals;
a restart is required to load the new scheduling code. Its latest recorded completed
cycles included alarm 8.354 seconds, site 13.391 seconds, incident 47.474 seconds,
APE 16.180 seconds and cells 4.906 seconds. These are individual local observations,
not production percentiles or a load-test guarantee. No processes were stopped.

Healthy-operation freshness is a target, not a five-minute guarantee: query retries,
replica conflicts, long source queries and background browser throttling can exceed
it. A newly committed cache can also wait for the next chart reload. Drill-down
screens are not all subscribed to the Overall Dashboard badge poll. Source data
completeness and hourly cell arrival are outside browser refresh control.
