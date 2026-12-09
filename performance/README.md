# NOC staging performance tests

Do not use production. This suite does not load the application's `.env`.
No live load test has been run until you supply and verify staging.

The current project is Flask/Jinja, with MSSQL IP alarm sources, PostgreSQL
incident/APE sources, and optional ClickHouse cells. The example API paths in
the request are not present in this project. Tests use the real HTML endpoints:

| Name | Real route | Purpose |
|---|---|---|
| summary | `/dashboard/live-badges` | 77 keyed card counts, local caches |
| active_alarms | `/drilldown?scope=IP%20Telcotech%2FCellcard&type=CRC&label=CRC&title=CRC` | TCT CRC alarm rows |
| dashboard | `/` | initial dashboard rendering |
| acknowledge | `/alarms/acknowledge` | optional tagged form POST with CSRF |

There is no existing devices-by-POP JSON API. Add only a real confirmed route to
`endpoints` after checking it; do not treat a 404 or login page as a pass. Cells
routes can be added if enabled in staging. HTTP tests do not measure browser FPS,
JavaScript render time, PySide6 painting, or static asset/CDN loading.

## Files

- `staging.example.json`: explicit host, isolated DB names, endpoints, SLA and named queries.
- `safety.py`: staging checks, protected production hosts, DNS checks and dedicated credentials.
- `run_k6.py`: safe preflight and k6 runner. It does not install k6 automatically.
- `k6/dashboard.js`: normal, stress, spike, soak and smoke workloads, optional acknowledgments.
- `k6/settings.mjs`: pure safety/profile helpers, covered by offline Node tests.
- `mssql_fixtures.py`: native fake POP/device/alarm fixtures and run-specific cleanup.
- `verify_updates.py`: per-alarm visibility, missing/duplicate rows and a distinct-POP count oracle.
- `ack_test.py`: verifies tagged IDs, exports limited write fixtures, and verifies source writes.
- `database.py`: plans, top query statistics, DB capacity and concurrent PostgreSQL source reads.
- `monitor.py`: connection pressure and optional host/process CPU/RSS JSONL samples.
- `index_candidates.sql`: exact PostgreSQL index candidates for DBA review; never auto-applied.
- `report.py`: k6 endpoint CSV and results/report template.

Run all commands from the project root. Python commands below use PowerShell.
On Linux substitute your virtual environment's Python path and environment syntax.

## 1. Verify the staging installation

The staging web server must use staging MSSQL/PostgreSQL/ClickHouse databases and
its own instance directory. Confirm all workers and desktop launchers use these
same staging settings. Disable real Teams/Telegram delivery in staging. The load
generator cannot discover hidden source connection strings in a remote server;
checking only the browser hostname is not enough to prove isolation.

Copy the example file and edit it:

```powershell
Copy-Item performance/staging.example.json performance/staging.json
```

Set the actual `base_url`, `safety.allowed_hosts`, and expected database hosts and
names. Retain the protected production hosts and add any other production addresses.
Set `safety.databases_isolated` to `true` only after the above checks.

```powershell
$env:NOC_PERF_CONFIRM_STAGING='I_CONFIRM_ISOLATED_STAGING'
$env:NOC_PERF_BASE_URL='http://YOUR-STAGING-HOST:5000'
```

Use dedicated test credentials in these environment variables. Do not put secrets
in JSON, commands committed to Git, screenshots or reports:

- `NOC_PERF_TOKEN`: optional reverse-proxy/API bearer token.
- `NOC_PERF_COOKIE`: optional existing staging login cookie; cookie jars retain CSRF updates.
- `NOC_PERF_PG_DSN`: staging PostgreSQL DSN, matched to expected host/database.
- `NOC_PERF_MSSQL_HOST`, `NOC_PERF_MSSQL_DATABASE`, `NOC_PERF_MSSQL_USER`, `NOC_PERF_MSSQL_PASSWORD`.

Install k6 on the separate load-generator computer using its official installer.
The project virtual environment already has the database/HTTP dependencies.
`performance/requirements.txt` also lists optional `psutil` for server monitoring.

## 2. Start with smoke, then normal load

```powershell
.venv/Scripts/python.exe -m performance.run_k6 --config performance/staging.json --type smoke
.venv/Scripts/python.exe -m performance.run_k6 --config performance/staging.json --type load
```

Normal load: 20 users for 5 minutes. Each user polls both live endpoints every
10 seconds by default, including request time in that period. Each user also
requests the dashboard initially and about once a minute. Edit `poll_seconds` to
5 only when testing the newer five-second browser setting. Normal and peak user
values are explicit in JSON; run a constant-user load with `normal_users=100` to
confirm peak steady-state capacity. Polls do not overlap within one virtual user.

The p95 threshold is 500 ms per endpoint. Transport errors and wrong response
content must both remain below 1%. A 200 login page is not a successful response.
Tests exit nonzero when k6 thresholds fail; do not hide that exit code.

## 3. Stress, spike and soak

Run one profile at a time, with monitoring active:

```powershell
.venv/Scripts/python.exe -m performance.run_k6 --config performance/staging.json --type stress
.venv/Scripts/python.exe -m performance.run_k6 --config performance/staging.json --type spike
.venv/Scripts/python.exe -m performance.run_k6 --config performance/staging.json --type soak
```

- Stress ramps through 10, 20, 50, 100, 200 and 400 users, one minute per stage.
  This is a bounded stress test, not an instruction to crash a database. Review
  stage p95/errors and monitoring. Stop manually if DB pressure or failures are
  unsafe. If every stage passes, the limit was not reached. A ramp target is not
  a proven steady-state capacity: confirm the candidate level in a separate
  constant-user run. The report must not invent an exact break point.
- Spike holds 10 users, jumps to 200 in one second, holds two minutes, then returns.
- Soak uses 20 users for one hour. Observe RSS/connections after warmup and after
  the test; growth alone does not prove a memory leak. The test itself cannot
  guarantee long-term reliability from one hour of observation.

## 4. Prepare realistic native alarm data

IP alarm writes target MSSQL `noc.TBL_PPD`, not a new PostgreSQL table that the
application never reads. Start with a clone of realistic staging data and inspect
required columns before generating anything:

```powershell
.venv/Scripts/python.exe -m performance.mssql_fixtures --config performance/staging.json schema
```

If native tables have extra NOT NULL/no-default columns, put valid staging-only
values in `mssql.defaults` for the relevant table. Required columns and lengths
are checked; the tool does not invent foreign-key references or alter schemas.
Only after reviewing the target and schema, enable tagged writes:

```powershell
$env:NOC_PERF_ALLOW_WRITES='TEST_DATA_ONLY'
.venv/Scripts/python.exe -m performance.mssql_fixtures --config performance/staging.json generate --rows 10000 --active-fraction 0.01 --output performance/results/bulk-run.json
```

After that small test succeeds, use `--rows 1000000` or your actual production
row count. This inserts that many additional rows; it does not truncate or replace
existing rows. Default fake data spans 30 days, mixes four alarm types and has
1% active alarms. Match the active/history ratio, POP/device cardinality, skew,
column widths and hardware to production for meaningful capacity conclusions.
One run uses one tagged POP and device, so this alone does not reproduce a full
multi-POP production topology. Repeat runs/add a representative staging clone
when testing that cardinality. No production-size claim is made from 10,000 rows.

The manifest is written before committing fixtures, so cleanup is possible after
an interrupted insert. It records a UUID marker and dedicated benchmark IP.
Foreign-key/default constraints may still require staging schema adjustments.

## 5. Insert 50 active alarms per second while under load

Run the HTTP load in one terminal. In another terminal:

```powershell
.venv/Scripts/python.exe -m performance.mssql_fixtures --config performance/staging.json generate --rows 15000 --rate 50 --batch-size 50 --output performance/results/live-run.json
```

This commits approximately 50 active CRC alarms/second for five minutes. Slow DB
writes reduce achieved rate; check actual elapsed time. In a third terminal, after
the manifest appears:

```powershell
.venv/Scripts/python.exe -m performance.verify_updates --config performance/staging.json --run performance/results/live-run.json --seconds 360 --freshness-seconds 10 --output performance/results/visibility.json
```

The observer reads the writer's committed-ID journal and checks actual alarm rows.
It counts an ID once per table row, not twice for the acknowledgment/clear buttons.
It reports missing/duplicate IDs and maximum commit-to-API visibility. Once writes
finish, it compares the CRC card to a stable native-source oracle: distinct mapped
POPs plus the app's unlinked-row definition. Multiple alarms at one POP must not
increase the card once per alarm. The observer also adds real HTTP/DB work, so
record that workload in the report. It is not a no-cost external observer.

A 10-second source sync plus observer polling/network time cannot guarantee every
new row is visible within 10 seconds. The strict test may correctly fail this
SLA even without a bug. Report the measured delay; do not change test timestamps
or loosen the SLA silently. This checks API data, not browser DOM visibility.

## 6. Acknowledge only generated alarms

First export IDs whose native source records match the run marker:

```powershell
.venv/Scripts/python.exe -m performance.ack_test --config performance/staging.json --run performance/results/live-run.json --export performance/results/ack-fixture.json
$env:PERF_ACK_FIXTURE=(Resolve-Path performance/results/ack-fixture.json).Path
.venv/Scripts/python.exe -m performance.run_k6 --config performance/staging.json --type load
Remove-Item Env:PERF_ACK_FIXTURE
.venv/Scripts/python.exe -m performance.ack_test --config performance/staging.json --run performance/results/live-run.json --verify-file performance/results/ack-fixture.json
```

The optional k6 scenario acknowledges each exported ID once, at most 100 records,
using two VUs, CSRF and the real form endpoint. The source verifier catches a
successful HTTP redirect that did not produce the expected source write.
For one sequential test use `--index 0` instead of `--export`.

## 7. Database query plans, statistics and concurrency

Only dedicated staging PostgreSQL credentials are accepted. Plans run under a
read-only session, with a 30-second statement limit. An estimated plan does not
measure execution time; `--analyze` actually executes the query:

```powershell
.venv/Scripts/python.exe -m performance.database --config performance/staging.json --mode plans --analyze --output performance/results/plans.json
.venv/Scripts/python.exe -m performance.database --config performance/staging.json --mode stats --output performance/results/pg-stats.json
.venv/Scripts/python.exe -m performance.database --config performance/staging.json --mode concurrent --clients 5 --seconds 60 --output performance/results/db-concurrency.json
```

Edit `queries` to include the slowest named queries found in worker logs and
pg_stat_statements, with all required parameters. Do not assume these three are
the slowest. Query stats are cumulative since their last reset, so capture before
and after. The suite does not reset shared statistics or install extensions.
If pg_stat_statements is unavailable, have the DBA enable it in staging.

Concurrency stops starting new queries at the time limit; an in-flight query may
finish later. Throughput uses actual elapsed time. The tool refuses requested
clients that would approach 80% of max_connections at startup. Monitor during the
test too: other clients can connect afterward. Missing privileges can hide details.

Review exact candidate DDL in `index_candidates.sql`, existing indexes and actual
plans before DBA execution. Never execute it on PostgreSQL foreign tables or
against SQL Server. No index is automatically created or claimed to be missing.

## 8. Server monitoring

Run the monitor on the **staging server**, with its actual web/worker PIDs:

```powershell
.venv/Scripts/python.exe -m performance.monitor --config performance/staging.json --seconds 3700 --interval 10 --pid 1234 --pid 5678 --output performance/results/monitor.jsonl
```

Replace example PIDs. `psutil` is optional; without it only DB metrics are sampled.
CPU percentages for a process can exceed 100% across multiple cores. The first
nonblocking CPU sample is a warmup sample. Run the load generator on another
machine so its CPU does not distort server results.

Windows read-only live views:

```powershell
Get-Process python,pythonw -ErrorAction SilentlyContinue | Select-Object Id,CPU,WorkingSet64,Threads
Get-Counter '\Processor(_Total)\% Processor Time','\Memory\Available MBytes' -SampleInterval 5 -Continuous
```

`Get-Process CPU` is cumulative CPU seconds, not a percentage. Linux equivalents:

```sh
pidstat -u -r -p WEB_PID,WORKER_PID 5
vmstat 5
```

Run this read-only SQL in staging while tests run:

```sql
SELECT pid, application_name, state, wait_event_type, wait_event,
       now() - query_start AS query_age, left(query, 200) AS query
FROM pg_stat_activity
WHERE datname = current_database() AND state <> 'idle'
ORDER BY query_start;
```

For MSSQL, ask the DBA to inspect `sys.dm_exec_requests`, waits and connection
counts with the staging monitoring account. PostgreSQL metrics do not measure
MSSQL or ClickHouse capacity. Record sync duration/cache timestamps alongside OS
metrics. No long-term availability guarantee can come from one successful test.

## 9. Report and cleanup

Use the exact summary path printed by the k6 runner:

```powershell
.venv/Scripts/python.exe -m performance.report performance/results/k6-load-TIMESTAMP.json --output performance/results/report
.venv/Scripts/python.exe -m performance.mssql_fixtures --config performance/staging.json cleanup --run performance/results/live-run.json
.venv/Scripts/python.exe -m performance.mssql_fixtures --config performance/staging.json cleanup --run performance/results/live-run.json --execute
```

Repeat cleanup for every bulk run manifest. The first cleanup command only counts
rows. Execute removes only that run's tagged alarms, exact test IP mapping and
exact test POP; it refuses inventory referenced by unrelated records. It never
TRUNCATEs tables, drops schemas or touches files outside test results. Staging
workers remove deleted active rows on their next successful sync; history caches
may need their normal refresh. Keep the report and manifest until review ends.

## Offline checks available without staging

```powershell
.venv/Scripts/python.exe -m pytest tests/test_performance_suite.py -q -p no:cacheprovider
node --test tests/test_performance_settings.cjs
```

These test safety, workload settings, fixture isolation, count semantics and
report parsing. They are not 20/100/200-user capacity results. Without a verified
staging URL, isolated databases and k6, live load and insertion tests remain unrun.
