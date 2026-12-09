# Source database performance ? 7 December 2026

The intended flow is: configured five-minute source schedule (with staggered
job offsets), successful query, atomic cache commit, then five-second badge
polling. A five-minute poll does not guarantee five-minute end-to-end latency:
a change just after one poll waits nearly five minutes before query execution.
Neither database execution nor network/browser delivery is instantaneous.

## Verified source observations

A read-only catalog/estimated-plan inspection found public.object_138,
object_160, object_322 and object_324 are PostgreSQL foreign tables. The gateway
reported pg_is_in_recovery=false; this does not identify the upstream server's
replication role. No local indexes were reported for these foreign relations.
This does not prove indexes are absent on the upstream physical tables.

The alarm plan includes one foreign scan, two sorts and two window aggregation
nodes. Its status='Opened' and occurred_at IS NOT NULL filters are pushed to
the upstream query. The incident plan likewise pushes new/in_progress status
filters upstream; several foreign scans and joins remain. Estimated row counts
are small and should be reviewed against actual source cardinalities.

One real, read-only active-alarm query returned 6,191 rows in 7.382 seconds,
with zero pooled connections checked out afterward and no ORM transaction
opened. This query had a test-only 30-second statement limit. It was not
EXPLAIN ANALYZE or a controlled before/after benchmark, so it does not establish
a lasting speedup or production latency percentile.

## Application changes

The alarm, incident and INC-WO source repositories now use run_read_query().
It owns a short pooled connection/transaction, marks PostgreSQL transactions
read-only, materializes results, and releases the connection immediately on
success or error. It avoids holding the same ORM transaction during subsequent
CPU processing, local cache writes and retry backoff. ORM writes and other
existing run_query callers retain their existing interfaces.

retry_fetch() no longer retries permanent PostgreSQL error classes such as
undefined table/column, invalid query, invalid data or authentication errors.
Transient failures retain capped backoff, with DB_SYNC_RETRY_BUDGET_SECONDS=120
as the default elapsed budget for starting further attempts. A successful slow
result is retained. Failed reads do not replace the previous cache with zero.

The elapsed retry budget cannot interrupt an in-flight query. The configured
DB_STATEMENT_TIMEOUT_SECONDS (currently default 300) remains the separate
statement limit. These are safeguards, not mechanisms that make a scan faster,
and not a whole-cycle deadline for a scheduler containing many queries.

## Upstream DBA work for sustained performance

Inspect indexes and actual plans on the physical database behind the foreign
tables, not only the gateway. This read-only inventory query can be used there:

```sql
SELECT schemaname, tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN ('object_138', 'object_322', 'object_324', 'object_160')
ORDER BY tablename, indexname;
```

Compare actual rows, scanned rows, sort memory/spill and timing for the exact
application queries under representative load. Review active-alarm selectivity
and candidate partial indexes for Opened, non-null occurred_at rows; review
incident/WO status, date and join-key indexes. Check existing indexes first.
Foreign-table statistics and remote estimation settings also need review where
estimates differ strongly from actual rows. Statistics collection and index
creation are DBA changes and were not executed by this review.

Do not add a recent-date cutoff to active alarms simply to make the query faster:
that can hide long-running outages. Do not use LIMIT to silently truncate counts.
Incremental sync requires an authoritative changed-at watermark and reliable
clear/deletion events before replacing the existing full active snapshot logic.

## Validation and deployment

Initial targeted coverage: 130 tests passed across read-connection lifecycle,
retry helpers, incident/APE synchronization, notification reports and config.
Final lifecycle/retry/scheduler/configuration suite: 74 passed. Project-wide
  Python lint passed.
No indexes, foreign-table options, source rows or real delivery ledgers were
modified. Restart the deployed worker after copying the changed code. For a
reliable timing target, monitor query/cycle durations and cache ages over many
cycles, including peak load and source-failure recovery. Exact scheduled-second
completion cannot be promised by this polling architecture.
