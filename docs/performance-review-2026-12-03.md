# Local performance review - 3 December 2026

## Method

Used isolated temporary databases with 44,000 synthetic cells, three vendors and
3,753 generated site codes. Both the current and exact previous-week hourly snapshots
were populated. No production data, source queries, alert delivery, deployment or private
configuration changes were used. Each HTTP path was requested four times; warm figures
are medians of the final three requests. Measurements are local samples, not an SLA.

## Measurements

| Path | Before warm median | After warm median | Response bytes after |
| --- | ---: | ---: | ---: |
| Cells overview | 0.7630s | 1.0940s | 29,029 |
| Cells PRB drilldown | 1.7058s | 0.6397s | 2,256,036 |
| Cells CSV export | 1.9056s | 0.6786s | 2,273,429 |
| Overall dashboard (empty isolated dashboard cache) | 0.0194s | 0.0270s | 80,413 |
| Performance chart fragment (empty isolated cache) | 0.0080s | 0.0062s | 26,897 |

Overview computation was not intentionally changed and timing varied under local machine
load; no overview speedup is claimed. Empty dashboard/cache measurements are baseline
rendering checks, not representative production database-load results. Drilldown and
export byte sizes were unchanged across the two runs. All 44,000 poor PRB cells remain
available; there is no new row cap or shorter cache lifetime.

## Optimization

Cell detail/export requests no longer compute eight unused card summaries or load and
decode the previous-week snapshot. CSV requests skip constructing the browser-only
virtual table arrays. Selected KPI classification is evaluated once per row rather than
again when copying matching rows. Overview retains all eight card counts and exact
previous-week comparison. Search normalization is performed once per request.

No process-global snapshot cache was added, so successful refreshes are still visible
without a new memoization delay. Existing service/repository defaults remain compatible.

## Browser and regression verification

Headless Edge with 44,000 synthetic cells: drilldown ready in 2.159s, 26 initial DOM table
rows and 25 at the bottom; final record reachable. Mobile width 390 had no page overflow.
No JavaScript errors occurred. This demonstrates bounded rendering, not a measured FPS
or a guarantee for every production device/network.

29 related Python tests passed (Cell calculations, routes, CSV, browser scrolling/mobile,
and dashboard lazy loading). Tests verify optimized output preserves all matching rows,
counts and exact previous-week reads when requested. Ruff checks passed.

Production worker/query latency and concurrent-user load were not measured. Source
formulas, thresholds, refresh schedules, notification behavior and saved data are unchanged.
