# Project review - 3 December 2026

## Scope and evidence

Reviewed the current local project, with focused inspection of Cells source selection,
thresholds, cache refresh, CSV, browser scrolling, worker health, and incident Teams
notification/report behavior. Existing working-tree changes were preserved.

- Full Python regression suite: 1,053 passed in 384.20 seconds.
- After the production configuration safeguard: 37 configuration and Cells tests passed,
  including the Edge browser scrolling/mobile test. The full suite preceded this guard.
- All 16 JavaScript behavior tests passed.
- All 309 Python files parsed successfully before the guard; subsequent edited files
  were imported and tested successfully.
- All 21 application JavaScript files passed node syntax checks.
- Repository-wide application, webhook, scripts and tests Ruff checks passed after edits.
- No service/repository imports of app.routes or previously used test incident IDs were
  found in the reviewed runtime service/repository paths.

## Correction

Production startup now rejects a missing, blank or change-me SECRET_KEY before extensions,
cache initialization or worker startup. A configured private key remains unchanged.
Development/testing behavior is preserved. Private .env files were not edited.

## Cells findings

The eight configured thresholds are business rules supplied from the user's Grafana
panel, not values discovered in database threshold columns. Measurements use the selected
hour's ClickHouse counters, grouped by cell, with distinct vendor/cell identities.
There is no fixed 45-cell or Top-N cap. Overview/drilldown/CSV share classification rules.

The worker defaults to a five-minute refresh and selects the latest ended clock hour
present across Huawei, Nokia and ZTE within 48 hours. Source completeness cannot be
proven merely by the presence of an hour. Upstream ingestion frequency was not measured
in this review. The measured hour and successful cache-refresh timestamp describe
different events; separate freshness warnings remain in place.

Source errors, duplicate identities and incomplete vendor responses preserve the previous
snapshot. Missing, invalid and poor measurements remain separate. Large drilldowns use
bounded DOM rows while CSV includes all matching measurements. The browser tests cover
scrolling to the last measurement and mobile layout.

## Limits

This is local automated verification and focused code review, not proof of zero defects
or a production load test. No live production deployment, source writes, Teams messages,
commits, pushes or ZIP builds were performed during this review. Power Automate rendering,
production configuration and upstream counter semantics still require their own runtime
validation. Keep the existing private configuration and complete instance data on deployment.
