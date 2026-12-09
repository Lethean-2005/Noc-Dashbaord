# Cells data verification - 8 December 2026

## Scope

Read-only comparison for ZTE, site 1969, measured hour 2026-12-08 09:00:00 (Asia/Phnom_Penh). The two cell names were taken from the supplied Grafana screenshot. No graph, source update, live cache write, worker restart or alert send was performed.

A single bounded ClickHouse query read the raw counter sums for both cells. Eight KPIs per cell were independently calculated using the supplied Grafana per-cell formulas and compared with the saved local snapshot. All 16 values matched within floating-point tolerance.

## Values

| KPI | 4EZMKD196901010 | 4EZMKD196903012 | Unit |
| --- | ---: | ---: | --- |
| DL PRB utilization | 7.45 | 30.03 | % |
| DL user throughput | 8.44 | 4.92 | Mbps |
| UL user throughput | 2.56 | 1.93 | Mbps |
| Call setup success | 99.58 | 99.91 | % |
| E-RAB call drop | 0.00 | 0.00 | % |
| RRC setup success | 99.68 | 100.00 | % |
| E-RAB setup success | 99.90 | 99.91 | % |
| Availability | 100.00 | 100.00 | % |

UL throughput must be at least 2 Mbps. The first cell is Normal at 2.555320 Mbps; the second is Poor at 1.933360 Mbps. Therefore the UL card should show 1 poor cell out of these 2 selected cells, matching the screenshot cell count. The other seven KPI cards should show 0 poor cells for this selection.

## Application verification

The real saved snapshot was copied into an isolated temporary test cache. Each individual cell and both cells together were checked across all eight metrics: 24 selection/KPI combinations. Card counts, poor-cell drilldown rows and CSV contents agreed. Page reads were guarded against direct source queries. The original cache was opened in read-only mode.

The local worker status was healthy when inspected. The Cells job used a 300-second interval and last succeeded at 2026-12-08 14:02:48 Cambodia time, taking 3.949 seconds, with no reported error or stall. This is an observation at verification time, not a guarantee of future query duration.

## Reproduce the comparison

Choose Vendor ZTE, Site code 1969 and the two cell names above. Set From to 2026-12-08 09:00:00 and To to 2026-12-08 09:59:59, then apply. The displayed measured hour must be 09:00. Clicking the UL card should list only 4EZMKD196903012.

The default Latest available hour selection can show newer values. That does not indicate a mismatch with this historical screenshot. The Cells page reads newly saved data on page refresh; this verification does not add automatic refresh.

## Limits

This verifies the two sampled ZTE cells at one hour. It does not establish data parity for every vendor, site or historical hour. Grafana site-level Latest Value is a separate aggregation and is not the reference for these per-cell counts. No site-level KPI aggregation was added or changed.
