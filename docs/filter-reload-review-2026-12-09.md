# Filter and reload review, 9 December 2026

Reviewed shared filter positioning, dashboard fragment requests, Cells dropdown requests and page asset caching. Existing behavior already debounces searches, cancels superseded requests, ignores stale responses, prevents duplicate in-flight requests for the same section URL and bounds stalled requests. No cache TTL or source synchronization schedule was changed.

Fixed a Cells pagination interaction: the Load more button and status message now sit outside the scrolling option list. Bringing the button into view no longer triggers automatic pagination that moves or hides the button before the click. Automatic loading at the end of the options list is preserved. The existing cascade/apply browser test reproduced the failure and passed after this change.

Added `tests/test_reload_cache.py` to verify successful repeated navigation, filtered Cells navigation and conditional static requests. Unchanged scripts returned HTTP 304 with no response body. Versioned assets retain public cache headers; users can reuse their cached scripts on normal navigation.

Three sequential Flask test-client requests per page, using a fresh temporary empty database:

| Page | First request (ms) | Median of three (ms) |
| --- | ---: | ---: |
| Dashboard | 320.46 | 8.06 |
| Cells | 79.99 | 9.62 |
| Cells filtered to Huawei | 7.28 | 7.28 |
| Incident drilldown | 51.74 | 6.71 |

The first requests include template compilation. These are local isolated measurements, not production timings, a before/after optimization claim, browser paint measurements or a load test. Populated-table behavior is checked separately with 2,000-row browser fixtures and the existing Cells browser suite. Slow source queries, network latency and much larger production datasets require their own measurements before a response-time guarantee can be made.

No production data, environment settings, notifications or source databases were modified.
