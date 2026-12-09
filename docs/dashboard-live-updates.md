# Dashboard updates

Source sync jobs honor their configured intervals. A 300-second source job
starts on its five-minute clock schedule, using its existing staggered offset.
The former four-minute cap has been removed. Faster IP alarm jobs retain their
own configured intervals. Notification schedules are unchanged.

After a successful source query, the worker saves the local cache and triggers
VIP derivation where required. Overall Dashboard badge counts poll that local
cache every five seconds by default (DASHBOARD_LIVE_INTERVAL_SECONDS=5).
Successful request time is included in the polling interval, rather than added
to a full extra interval. Requests never overlap; slow successes wait at least
one second before another request, and failures wait the configured interval.
Hidden tabs pause and resume immediately when visible. Failed requests retain
the previous counts. No additional source database queries are made by polling.

Polling replaces only badge text and colors, preserving filters, focus, dialogs
and scroll. Historical charts and open drill-downs have separate refresh paths;
this is not a claim that every table updates on this interval. Cells still needs
a page refresh. The measured hour is separate from the cache refresh time.

Neither query completion nor browser delivery can be guaranteed at the exact
scheduled second. Network delays, source query duration, retries, browser
throttling and failures can exceed the display target. Restart the worker and
web process after deployment; existing production .env files need the explicit
DASHBOARD_LIVE_INTERVAL_SECONDS=5 setting to opt into this shorter cadence.


## Unchanged responses and safe chart refresh

The live-count endpoint now returns a weak ETag for its rendered HTML. The
browser sends that validator on later polls. The server still reads current
counts and renders the current representation; identical results return 304
with no response body. Changed counts return 200 immediately with a new tag.
The comparison supports Flask-Compress's encoding suffixes such as :gzip.
No cross-request count cache or TTL was added. This saves repeated HTML transfer
and browser parsing, not the underlying count-calculation cost. Old clients that
do not send a validator still receive normal HTML. Failed polls retain counts.

Periodic chart refresh no longer forces a full-page reload after a fixed
30-second deadline. It waits while a form has focus, a filter/dialog is open,
a request is busy, or the tab is hidden. Counts continue polling independently.
Historical charts can therefore remain older while the user is working; this
protects drafts and does not claim charts have the same refresh as badges.

Verification: 21 isolated Python/dashboard/browser tests and 16 JavaScript
request/filter/idle-refresh tests passed. Changed/unchanged and gzip validators,
failed-request recovery, preserved inputs and zero-count updates were checked.
No load tests or source database writes were used.


## Rapid clicks, slow sections and repeated writes

Graph/performance filter submissions coalesce changes for 150 milliseconds
before sending the latest request. Repeating the same pending request does not
restart it. Superseded responses cannot overwrite a newer selection. Cancelling
a browser request does not promise cancellation of work already running in Flask.

Fragment requests have a 20-second browser deadline, covering both response
headers and body. On timeout/failure the current cards and URL remain, busy state
clears, and users can retry. Unexpected graph roots or missing trend markup are
rejected instead of replacing valid cards with unrelated HTML. Lazy trend and
popup reads use the same bounded fetch helper. A failed lazy trend load stops
automatic observer retries and exposes the existing manual Retry control.

Acknowledge/Clear forms block duplicate submissions while a write is pending.
Only submit controls enabled by this guard are restored on back/forward cache
navigation. Other disabled controls remain disabled. There is no automatic write
retry because a failed response does not establish that the write failed.

Validation: 30 local simulated JavaScript regressions passed, including rapid
clicks, ignored cancellation, stalled transports/bodies, retry, invalid HTML,
filters, draft protection and duplicate form submissions. 27 isolated dashboard/
browser tests and 91 alarm/restore/impact regressions passed. Python lint, changed
JavaScript syntax and whitespace checks passed. No load tests or live alarm
writes were run. These safeguards do not guarantee that a small VM cannot slow
under repeated full-page refreshes, heavy charts or concurrent users.


## Live refresh reliability review - 9 December 2026

The 15-second live-count deadline now bounds both headers and body, including a
transport that ignores abort. A timed-out request releases its pending state and
normal polling can resume. Hiding/restoring the tab or returning from browser
back/forward cache requests an immediate refresh after pending work is cancelled.
Pages without any displayed live-count targets do not poll this endpoint.

The browser validates every returned count and all currently displayed keys
before changing any value or color. Invalid or incomplete responses keep the
last valid display and enter retrying state; their ETag is not accepted. Every
displayed copy of a repeated badge key updates. A 304 response is accepted only
after a valid representation has supplied a validator.

The live-count services share one short request-scoped SQLite WAL read snapshot,
including congestion exclusion reads. A concurrent worker commit cannot mix old
and new versions of those tables within the response. This is a local cache
consistency guarantee, not a guarantee that separately scheduled upstream jobs
all measured data at the same instant. The read transaction is released before
waiting for another browser poll; writers keep their existing transactions.

Count-only ISP/EZE/TCT reads now use the existing projection repository without
unneeded ordering. Blacklist matching reads only its four identity fields;
the full management view and exclusion/restore writes retain their interfaces.
Count definitions, deduplication rules, source intervals and notification
schedules were preserved. No cross-request count TTL or source query was added.

Validation included 50 isolated Python regressions and 41 offline JavaScript
checks. Five paired read-only count computations on a frozen cache snapshot
matched all 12 groups exactly. Median execution was 71.482 ms on the baseline
read path and 70.937 ms after the changes; this difference is within ordinary
local variability and is not evidence of a meaningful speed increase. No HTTP
load test, source database write, live alert or production restart was performed.
