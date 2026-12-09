"""Reloads reuse versioned assets; measurements use an isolated empty cache."""
from statistics import median
from time import perf_counter


def test_versioned_assets_support_cached_reload(client):
    for asset in ('js/table-window.js', 'js/table.js', 'js/filter-dropdowns.js'):
        first = client.get('/static/' + asset + '?v=reload-check')
        assert first.status_code == 200
        assert first.cache_control.public
        assert first.cache_control.max_age > 0
        assert not first.cache_control.no_cache
        second = client.get('/static/' + asset + '?v=reload-check', headers={
            'If-None-Match': first.headers['ETag'],
        })
        assert second.status_code == 304
        assert not second.data


def test_repeated_navigation_and_filters(client):
    paths = (
        '/', '/cells', '/cells?vendor=Huawei',
        '/drilldown?title=Incident&label=Incident&scope=Incident',
    )
    measurements = {}
    for path in paths:
        durations = []
        for _ in range(3):
            start = perf_counter()
            response = client.get(path)
            durations.append(round((perf_counter() - start) * 1000, 2))
            assert response.status_code == 200
        measurements[path] = {'median_ms': median(durations), 'runs_ms': durations}
    print('\nIsolated empty-cache navigation (not a load test):', measurements)
