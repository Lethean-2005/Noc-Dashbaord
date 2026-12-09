# Local development guide

Prepared 7 December 2026. This is an organization guide and staged cleanup plan. No application files have been moved or removed.

## Folder responsibilities

| Location | Responsibility |
| --- | --- |
| `run.py` | Web server entry point; normally ensures the independent worker is running |
| `worker.py` | Source synchronization, scheduled notifications, worker health and shutdown |
| `app/routes/` | HTTP input, validation and responses |
| `app/services/` | Feature rules, calculations and workflows |
| `app/repositories/` | Source and local cache data access |
| `app/database/queries/` | Source SQL with bound parameters |
| `app/database/` | Connections, query loading and local schema initialization |
| `app/templates/` | Server-rendered pages and shared partials |
| `app/static/` | Browser code, styles and application assets |
| `webhook/` | External notification adapters |
| `tests/` | Regression tests using isolated data and delivery mocks |
| `scripts/` | Existing deployment, diagnostics and manual tools; preserve these files |
| `docs/` | Architecture, feature guides and verification records |
| `performance/` | Optional staging performance tools; no load tests required for this local review |
| `instance/` | Persistent cache, saved data and delivery history; preserve |
| `.env` | Active local environment; private |
| `env.production` | Private VM configuration prepared separately; not loaded automatically |
| `.env.example` | Configuration reference without live credentials |
| `deploy_zips/` | Generated releases; keep separate from application source |
| `logs/` | Runtime diagnostic output |

## Data and process flow

Source databases -> scheduled worker -> local SQLite cache -> repositories -> services -> routes -> browser.

PostgreSQL provides site, alarm and incident data. SQL Server provides ISP alarm and inventory data. ClickHouse provides Cell Performance measurements. The web process serves cached dashboard data; synchronization belongs to the independent worker. Shared application wiring registers features, while the worker owns their execution.

A five-minute schedule describes the interval between scheduled starts. Source query time, retries and browser processing add to the time until data is visible. The measured hour describes source measurements; the cache refresh timestamp describes when a successful snapshot was stored.

## Working locally

From the project root in PowerShell:

```powershell
.venv\Scripts\python.exe worker.py --check
.venv\Scripts\python.exe worker.py --status
```

`--check` validates configured schedules without synchronizing or sending notifications. `--status` reads worker health without starting jobs. Inspect the private local notification settings before starting a worker: a normal startup can run enabled delivery jobs.

Start the application when local settings are ready:

```powershell
.venv\Scripts\python.exe run.py
```

For shutdown, close the web process normally and verify worker status. If the worker is still active, request a graceful stop and wait for in-flight work:

```powershell
.venv\Scripts\python.exe worker.py --stop
.venv\Scripts\python.exe worker.py --status
```

Do not copy files over an application while its worker is still using them.

## Adding a feature

1. Put its source SQL in `app/database/queries/` and its data access in the corresponding repository.
2. Implement calculations and workflow rules in a feature service.
3. Add the route, template and browser assets using the existing feature conventions.
4. Register the route and, if required, its independent worker job using the existing wiring.
5. Test boundary values, missing source data, duplicate records and failed refreshes with isolated data.

Routes call services; services call repositories. Services and repositories must not import routes. Existing source adapters and scheduling code may use Flask configuration; this guide does not claim every older module already follows every ideal boundary.

## Staged architecture cleanup

Follow `docs/architecture.md`. Preserve existing URLs, public methods, count definitions, notification behavior and saved data.

| Priority | Candidate | Proposed scope |
| --- | --- | --- |
| 1 | `app/routes/dashboard.py` | Extract one route domain at a time while retaining blueprint endpoint compatibility |
| 2 | `app/services/incident/incident_service.py` | Extract status, SLA and trend calculations with delegating public methods |
| 3 | `app/database/cache.py` | Separate schema definitions from initialization; verify upgrades against an isolated older database |
| 4 | `app/services/incident/incident_sync_service.py` | Review enrichment and persistence boundaries after the smaller extractions are verified |

These are planned extractions, not completed changes. A static review found no absolute imports from `app.routes` in the 85 service and 77 repository Python modules. This is a limited dependency check, not proof of all runtime dependencies or unused code.

## Files retained

All existing files remain in place, including generated caches, logs, releases, reference documents, editor settings, tests and optional tools. A file is not considered unused just because its name is not imported: Flask templates, route registration, browser assets and manual scripts can have indirect callers.

No deletion, source relocation, commit, push, production deployment or load test is part of this preparation.
