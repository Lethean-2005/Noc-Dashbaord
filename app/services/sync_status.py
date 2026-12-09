"""Keep failed cache refreshes distinct from successful empty results."""


class CacheSyncError(RuntimeError):
    """At least one cache could not be refreshed during this cycle."""


def total_synced_rows(results):
    """Evaluate all independent steps before reporting failures to the worker."""
    failed = [name for name, count in results.items() if count is None]
    if failed:
        raise CacheSyncError("Cache refresh failed: " + ", ".join(failed))
    return sum(results.values())
