# VIP and Mentor alarm refresh

Mentor shows alarms for manually selected sites from the shared local APE alarm cache.
Those sites do not have to be VIP. Mentor status and alarm counts follow active
alarm rows only. Incidents and INC-WOs enrich existing alarm details; they never
create a synthetic Site Down alarm or keep a cleared alarm visible.

VIP/VVIP includes sites designated VIP or VVIP by either the PostgreSQL site master
or MSSQL VIP site cache, provided the site exists in the active site cache. Adding a
site to Mentor does not change either classification. Both cards display active alarm rows; Mentor does not have an incident-only fallback.

After a successful APE alarm refresh, VIP alarms are rebuilt locally immediately,
without waiting for the separate VIP timer. Successful site-master and MSSQL VIP-site
refreshes also trigger the local rebuild. The existing periodic VIP rebuild remains
as a fallback. A worker-process lock serializes overlapping rebuilds; new repository
instances avoid carrying an earlier 15-second memoized alarm copy into the rebuild.
VIP label matching trims whitespace without changing the classification definition.

A successful empty alarm result clears corresponding VIP rows. A failed source fetch
preserves previous source/derived data instead of pretending all alarms cleared.
Derived failures are reported as failures to worker health. Source polling frequencies
and alert-delivery schedules are unchanged. The open dashboard checks badge counts
from local caches every ten seconds. Restart the worker to load scheduler changes.

Cleared alarms disappear after the source marks them no longer Opened and the next
successful sync completes. Mentor removes Site Down from its counts and drilldown
even if the incident or INC-WO remains open. If no other alarm remains, the configured
site status is OK; otherwise other active alarm categories stay visible. Closing an
incident is not required to clear a Mentor alarm.

Fresh VIP rebuild timestamps do not establish that the APE source data is fresh.
During diagnosis on 7 December the main APE cache still had a 3 December source refresh
while a VIP rebuild timestamp was current. Source refresh failures/slow queries must
be checked independently; the local derivation change does not fix upstream delays.
No source records, VIP classifications, saved Mentor sites or notification settings
were changed during this work.
