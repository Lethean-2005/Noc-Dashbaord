"""Cell cards, source failure preservation and exact threshold boundaries."""

import csv
import io
from unittest.mock import patch
import pytest
from app.cell_kpis import KPIS
from app.repositories.cell.cell_cache_repository import save_snapshot, read_snapshots
from app.services.cell.cell_service import get_page
from app.services.cell.cell_sync_service import sync_cells


def cell(vendor="Huawei", name="CELL1234_A", **values):
    return dict(
        vendor=vendor,
        cell_name=name,
        site_code="1234",
        invalid=[],
        **{k.key: values.get(k.key, 0 if k.operator in (">", ">=") else 100) for k in KPIS},
    )


@pytest.mark.parametrize(
    "key,value,expected",
    [
        ("prb", 80, "Normal"),
        ("prb", 80.01, "Poor"),
        ("dl", 3, "Normal"),
        ("dl", 2.99, "Poor"),
        ("ul", 2, "Normal"),
        ("ul", 1.99, "Poor"),
        ("drop", 2, "Poor"),
        ("drop", 1.99, "Normal"),
        ("cssr", 98, "Normal"),
        ("rrc", 97.99, "Poor"),
        ("erab", 98, "Normal"),
        ("availability", None, "No data"),
        ("availability", 101, "Invalid"),
        ("prb", -1, "Invalid"),
    ],
)
def test_boundaries(key, value, expected):
    assert next(k for k in KPIS if k.key == key).status(value) == expected


def test_empty_page(client):
    response = client.get("/cells")
    assert response.status_code == 200
    assert b"No cell snapshot available yet" in response.data
    assert b"Cell Performance" in response.data


def test_counts_drilldown_export_and_filters(app, client):
    rows = [cell(name=f"C1234_{i}", prb=90) for i in range(1001)]
    rows += [cell("Nokia", prb=80), cell("ZTE", prb=None), cell(name="bad", prb=110)]
    save_snapshot("2026-11-26 08:00:00", rows)
    page = get_page()
    assert page["cards"][0]["counts"] == {"Poor": 1001, "Normal": 1, "No data": 1, "Invalid": 1}
    assert len(page["rows"]) == 1001
    exported = list(
        csv.reader(io.StringIO(client.get("/cells/export.csv").data.decode("utf-8-sig")))
    )
    assert len(exported) == 1002
    assert len(get_page(vendor="Nokia", status="All")["rows"]) == 1
    assert len(get_page(search="C1234_999")["rows"]) == 1
    assert client.get("/cells?metric=prb%3BDROP").status_code == 400
    assert b"C1234_1000" in client.get("/cells/drilldown").data
    assert b"<table" not in client.get("/cells").data
    assert b"/cells/drilldown?" in client.get("/cells").data


def test_exact_week_comparison(app):
    save_snapshot("2026-11-19 08:00:00", [cell(prb=90)])
    save_snapshot("2026-11-26 08:00:00", [cell(prb=80)])
    assert get_page()["cards"][0]["delta"] == -1


def test_failed_sync_preserves_snapshot(app):
    save_snapshot("2026-11-26 08:00:00", [cell()])
    before = read_snapshots()
    with patch(
        "app.services.cell.cell_sync_service.fetch_snapshot",
        side_effect=RuntimeError("source unavailable"),
    ):
        with pytest.raises(RuntimeError):
            sync_cells()
    assert read_snapshots() == before
    with patch(
        "app.services.cell.cell_sync_service.fetch_snapshot",
        return_value=("2026-11-26 09:00:00", []),
    ):
        with pytest.raises(ValueError):
            sync_cells()
    assert read_snapshots() == before


def test_get_page_never_queries_source(client):
    with patch(
        "app.repositories.cell.cell_source_repository.query_cells",
        side_effect=AssertionError("live query"),
    ):
        assert client.get("/cells").status_code == 200
        assert client.get("/cells/drilldown").status_code == 200


def test_shared_hour_selection():
    from app.repositories.cell.cell_source_repository import fetch_snapshot

    hours = [{"vendor": v, "hour": "2026-11-26 08:00:00"} for v in ("Huawei", "Nokia", "ZTE")]
    hours.append({"vendor": "Huawei", "hour": "2026-11-26 09:00:00"})
    rows = [cell(v) for v in ("Huawei", "Nokia", "ZTE")]
    with patch(
        "app.repositories.cell.cell_source_repository.query_cells",
        side_effect=[[r for r in hours if r["vendor"] == v] for v in ("Huawei", "Nokia", "ZTE")]
        + [[r for r in rows if r["vendor"] == v] for v in ("Huawei", "Nokia", "ZTE")],
    ) as query:
        hour, result = fetch_snapshot()
        assert hour == "2026-11-26 08:00:00"
        assert query.call_args.args[1] == {"hour": hour}
        assert result == rows


def test_threshold_text_is_readable():
    assert KPIS[0].target == "\u2264 80%"
    assert KPIS[1].target == "\u2265 3 Mbps"


def test_drilldown_links_preserve_metric_vendor_and_search(app, client):
    save_snapshot("2026-11-26 08:00:00", [cell("Nokia", prb=90, ul=1)])
    overview = client.get("/cells?vendor=Nokia&q=1234").get_data(as_text=True)
    assert "/cells/drilldown?metric=ul&amp;vendor=Nokia&amp;q=1234&amp;status=Poor" in overview
    detail = client.get("/cells/drilldown?metric=ul&vendor=Nokia&q=1234").get_data(as_text=True)
    assert "LTE UL User Avg Throughput" in detail
    assert "CELL1234_A" in detail
    assert "cell-kpi" not in detail
    assert "Back to cells" in detail
    assert "/cells/drilldown?metric=ul&amp;vendor=Nokia&amp;q=1234&amp;status=Normal" in detail
    assert "action=" not in detail or "cell-filters" in detail


def test_site_count_is_distinct_filtered_and_updates_with_snapshot(app, client):
    first = [
        cell("Huawei", name="A1234"),
        cell("Nokia", name="B1234"),
        cell("ZTE", name="C5678"),
        cell(name="NO_SITE"),
    ]
    first[2]["site_code"] = "5678"
    first[3]["site_code"] = ""
    save_snapshot("2026-11-26 08:00:00", first)
    assert get_page(include_details=False)["total"] == 4
    assert get_page(include_details=False)["site_count"] == 2
    assert get_page(vendor="Nokia")["site_count"] == 1
    assert get_page(search="NO_SITE")["site_count"] == 0
    for path in ("/cells", "/cells/drilldown"):
        html = client.get(path).get_data(as_text=True)
        assert "4 observed cells" in html
        assert "2 site codes" in html
    second = cell(name="D9012")
    second["site_code"] = "9012"
    save_snapshot("2026-11-26 09:00:00", [second])
    assert "1 observed cells" in client.get("/cells").get_data(as_text=True)
    assert get_page()["site_count"] == 1


def test_source_delay_and_cache_delay_are_independent(app, client):
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    from app.database.cache import get_cache_conn
    from contextlib import closing

    now = datetime.now(ZoneInfo("Asia/Phnom_Penh"))
    hour = (now - timedelta(hours=5)).strftime("%Y-%m-%d %H:00:00")
    save_snapshot(hour, [cell()])
    page = get_page()
    assert page["stale"] and not page["cache_stale"]
    with closing(get_cache_conn()) as conn, conn:
        conn.execute(
            "UPDATE cell_kpi_snapshots SET synced_at=?",
            ((datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat(),),
        )
    assert get_page()["cache_stale"]
    assert b"Cache refresh overdue" in client.get("/cells").data
    app.config["CELL_SOURCE_MAX_AGE_SECONDS"] = 86400
    assert not get_page()["stale"]
    assert get_page()["cache_stale"]


def test_detail_and_export_skip_unused_summaries_without_losing_rows(app):
    rows = [cell(name=f"C1234_{i}", prb=90) for i in range(250)]
    save_snapshot("2026-11-19 08:00:00", rows)
    save_snapshot("2026-11-26 08:00:00", rows)
    normal = get_page()
    compact = get_page(include_cards=False, include_table_rows=False)
    assert compact["rows"] == normal["rows"]
    assert compact["total"] == normal["total"] == 250
    assert compact["site_count"] == normal["site_count"]
    assert compact["cards"] == [] and compact["table_rows"] == []
    assert len(normal["table_rows"]) == 250
    latest, previous = read_snapshots(include_previous=False)
    assert latest["hour"] == "2026-11-26 08:00:00" and previous is None
    assert read_snapshots()[1]["hour"] == "2026-11-19 08:00:00"


@pytest.mark.parametrize(
    "time_range,expected",
    [
        ("30m", None),
        ("1h", None),
        ("3h", "2026-11-26 13:00:00"),
        ("6h", "2026-11-26 13:00:00"),
        ("12h", "2026-11-26 13:00:00"),
        ("24h", "2026-11-26 13:00:00"),
    ],
)
def test_time_ranges_filter_measurement_hour_and_exclude_future(
    app, monkeypatch, time_range, expected
):
    from datetime import datetime
    from app.services.cell import cell_service

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 26, 14, 30, tzinfo=tz)

    monkeypatch.setattr(cell_service, "datetime", FixedDateTime)
    for hour in ("2026-11-26 08:00:00", "2026-11-26 13:00:00", "2026-11-26 15:00:00"):
        save_snapshot(hour, [cell(prb=90)])
    page = get_page(time_range=time_range)
    assert (page["snapshot"]["hour"] if page["snapshot"] else None) == expected
    assert page["total"] == (1 if expected else 0)
    assert page["time_range"] == time_range


def test_range_changes_result_and_is_preserved_in_links_and_export(app, client, monkeypatch):
    from datetime import datetime
    from app.services.cell import cell_service

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 26, 14, 30, tzinfo=tz)

    monkeypatch.setattr(cell_service, "datetime", FixedDateTime)
    save_snapshot("2026-11-26 10:00:00", [cell(prb=90)])
    assert get_page(time_range="3h")["snapshot"] is None
    assert get_page(time_range="6h")["total"] == 1
    overview = client.get("/cells?time_range=6h").get_data(as_text=True)
    assert "time_range=6h" in overview
    for _, _, label in cell_service.TIME_RANGES:
        assert label in overview
    assert "time_range=6h" in client.get("/cells/drilldown?time_range=6h").get_data(as_text=True)
    exported = list(
        csv.reader(
            io.StringIO(client.get("/cells/export.csv?time_range=6h").data.decode("utf-8-sig"))
        )
    )
    assert len(exported) == 2 and exported[1][0] == "2026-11-26 10:00:00"
    empty = client.get("/cells?time_range=30m")
    assert b"No cached measurement hour in this time range" in empty.data
    assert client.get("/cells?time_range=7h").status_code == 400
    assert client.get("/cells/export.csv?time_range=7h").status_code == 400


def test_same_measured_hour_is_refreshed_when_counters_change(app):
    hour = "2026-11-26 08:00:00"
    save_snapshot(hour, [cell(prb=90)])
    assert get_page()["cards"][0]["counts"]["Poor"] == 1
    save_snapshot(hour, [cell(prb=70)])
    assert read_snapshots()[0]["hour"] == hour
    assert get_page()["cards"][0]["counts"]["Poor"] == 0
    assert get_page()["cards"][0]["counts"]["Normal"] == 1


def test_invalid_serialization_does_not_open_or_modify_cache(app):
    save_snapshot("2026-11-26 08:00:00", [cell(prb=90)])
    before = read_snapshots()
    with patch("app.repositories.cell.cell_cache_repository.get_cache_conn") as connect:
        with pytest.raises(ValueError):
            save_snapshot("2026-11-26 09:00:00", [cell(prb=float("nan"))])
        connect.assert_not_called()
    assert read_snapshots() == before


def test_source_hour_discovery_and_measurement_use_cambodia_timezone():
    from app.database.sql_loader import load_queries

    queries = load_queries("cell_kpis")
    for vendor in ("huawei", "nokia", "zte"):
        discovery = queries["hours_" + vendor]
        assert "toTimeZone(collecttime, 'Asia/Phnom_Penh')" in discovery
        assert "toStartOfHour(now('Asia/Phnom_Penh'))" in discovery
        assert "toDateTime({hour:String}, 'Asia/Phnom_Penh')" in queries["cells_" + vendor]


@pytest.mark.parametrize(
    "first,last",
    [
        ("", "now"),
        ("now", "now-1h"),
        ("now-10d", "now"),
        ("2026-13-01 12:00:00", "now"),
        ("now-1h", "2099-01-01 00:00:00"),
    ],
)
def test_custom_range_rejects_invalid_windows(client, first, last):
    response = client.get(
        "/cells", query_string={"time_range": "custom", "from": first, "to": last}
    )
    assert response.status_code == 400


def test_absolute_picker_preserves_snapshot_and_navigation(app, client):
    save_snapshot("2026-11-26 08:00:00", [cell(prb=90)])
    save_snapshot("2026-11-26 10:00:00", [cell(prb=10)])
    query = {"time_range": "custom", "from": "2026-11-26 07:00:00", "to": "2026-11-26 09:00:00"}
    page = get_page(time_range="custom", time_from=query["from"], time_to=query["to"])
    assert page["snapshot"]["hour"] == "2026-11-26 08:00:00"
    assert page["cards"][0]["counts"]["Poor"] == 1
    assert page["range_args"] == query
    html = client.get("/cells", query_string=query).get_data(as_text=True)
    assert "Absolute time range" in html and "Search quick ranges" in html
    assert "time_range=custom" in html and "from=2026-11-26" in html
    exported = client.get("/cells/export.csv", query_string=query)
    assert exported.status_code == 200
    assert "2026-11-26 08:00:00" in exported.get_data(as_text=True)
    assert "2026-11-26 10:00:00" not in exported.get_data(as_text=True)


def test_relative_custom_range_uses_one_clock():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.services.cell.cell_time_range import resolve_window

    now = datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo("Asia/Phnom_Penh"))
    first, last = resolve_window("now-2d", "now", now)
    assert (last - first).total_seconds() == 172800
    assert last == now


def test_date_only_range_expands_to_full_days():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.services.cell.cell_time_range import resolve_window

    now = datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo("Asia/Phnom_Penh"))
    first, last = resolve_window("2026-12-06", "2026-12-08", now)
    assert first.strftime("%H:%M:%S") == "00:00:00"
    assert last.strftime("%H:%M:%S") == "23:59:59"


def test_multiselect_filters_match_exact_values_and_preserve_links(app, client):
    rows = [cell(name="A", prb=90), cell(name="B", prb=90), cell(vendor="Nokia", name="N", prb=90)]
    rows[0]["site_code"] = "0001"
    rows[1]["site_code"] = "0002"
    rows[2]["site_code"] = "0003"
    save_snapshot("2026-12-08 08:00:00", rows)
    page = get_page(vendor=("Huawei", "Nokia"), sites=("0001", "0003"), cells=("A", "N"))
    assert page["total"] == 2
    assert page["cards"][0]["counts"]["Poor"] == 2
    assert get_page(sites=("000",))["total"] == 0
    query = [
        ("vendor", "Huawei"),
        ("vendor", "Nokia"),
        ("site", "0001"),
        ("site", "0003"),
        ("cell", "A"),
        ("cell", "N"),
    ]
    overview = client.get("/cells", query_string=query)
    assert overview.status_code == 200
    html = overview.get_data(as_text=True)
    assert "site=0001" in html and "site=0003" in html and "cell=A" in html
    exported = client.get("/cells/export.csv", query_string=query)
    data = list(csv.reader(io.StringIO(exported.data.decode("utf-8-sig"))))
    assert len(data) == 3
    assert {row[2] for row in data[1:]} == {"A", "N"}
    assert client.get("/cells?vendor=Unknown").status_code == 400


def test_filter_options_are_distinct_paged_searchable_and_dependent(app, client):
    rows = [cell(name=f"CELL_{i:04d}") for i in range(205)]
    for i, row in enumerate(rows):
        row["site_code"] = f"{i:04d}"
    rows.append(dict(cell(vendor="Nokia", name="NOKIA_ONLY"), site_code="9999"))
    save_snapshot("2026-12-08 08:00:00", rows)
    first = client.get("/cells/filter-options?kind=site&vendor=Huawei").get_json()
    assert len(first["values"]) == 100 and first["total"] == 205
    assert first["values"][0] == "0000" and first["next_offset"] == 100
    second = client.get("/cells/filter-options?kind=site&vendor=Huawei&offset=100").get_json()
    assert not set(first["values"]) & set(second["values"])
    assert client.get("/cells/filter-options?kind=cell&site=0001").get_json()["values"] == [
        "CELL_0001"
    ]
    assert client.get("/cells/filter-options?kind=cell&vendor=Nokia").get_json()["values"] == [
        "NOKIA_ONLY"
    ]
    assert client.get("/cells/filter-options?kind=cell&search=0204").get_json()["values"] == [
        "CELL_0204"
    ]
    assert client.get("/cells/filter-options?kind=site&time_range=30m").get_json()["values"] == []
    for url in ("kind=wrong", "kind=cell&offset=-1", "kind=site&offset=bad"):
        assert client.get("/cells/filter-options?" + url).status_code == 400


def test_historical_selection_uses_latest_cache_for_freshness(app):
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    from contextlib import closing
    from app.database.cache import get_cache_conn

    now = datetime.now(ZoneInfo("Asia/Phnom_Penh"))
    old_hour = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:00:00")
    new_hour = (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:00:00")
    save_snapshot(old_hour, [cell(prb=90)])
    save_snapshot(new_hour, [cell(prb=20)])
    with closing(get_cache_conn()) as conn, conn:
        conn.execute(
            "UPDATE cell_kpi_snapshots SET synced_at=? WHERE hour=?",
            ((datetime.now(timezone.utc) - timedelta(days=2)).isoformat(), old_hour),
        )
    first = datetime.fromisoformat(old_hour)
    page = get_page(
        time_range="custom",
        time_from=old_hour,
        time_to=(first + timedelta(minutes=59)).isoformat(sep=" "),
    )
    assert page["historical"] and page["snapshot"]["hour"] == old_hour
    assert not page["stale"] and not page["cache_stale"]
    assert page["cards"][0]["counts"]["Poor"] == 1


def test_options_reuse_revision_and_refresh_same_hour(app):
    from app.repositories.cell.cell_cache_repository import _option_identities

    _option_identities.cache_clear()
    hour = "2026-12-08 09:00:00"
    save_snapshot(hour, [cell(name="FIRST")])
    assert get_page(options_kind="cell")["values"] == ["FIRST"]
    before = _option_identities.cache_info()
    assert get_page(options_kind="site")["values"] == ["1234"]
    assert _option_identities.cache_info().hits == before.hits + 1
    save_snapshot(hour, [cell(name="SECOND")])
    assert get_page(options_kind="cell")["values"] == ["SECOND"]
    assert _option_identities.cache_info().maxsize == 2


def test_option_identity_cache_is_immutable(app):
    from app.repositories.cell.cell_cache_repository import read_option_snapshot

    save_snapshot("2026-12-08 09:00:00", [cell(name="FIRST")])
    result = read_option_snapshot()
    assert isinstance(result["rows"], tuple)
    assert result["rows"] == (("Huawei", "1234", "FIRST"),)
    with pytest.raises(TypeError):
        result["rows"][0][0] = "Other"


def test_missing_measurements_show_coverage_note(app, client):
    save_snapshot("2026-12-08 09:00:00", [cell(prb=None)])
    html = client.get("/cells").get_data(as_text=True)
    assert "1 no data" in html
    assert 'aria-label="0 poor cells"' in html


def test_empty_cells_page_shows_unavailable_counts(client):
    html = client.get("/cells").get_data(as_text=True)
    assert html.count('aria-label="No measurement"') == 8
    assert "No cell snapshot available yet" in html


def test_virtual_table_orders_site_before_cell(app):
    save_snapshot("2026-12-08 09:00:00", [cell(name=f"CELL_{i}", prb=90) for i in range(201)])
    page = get_page(metric="prb")
    assert page["table_rows"][0][:3] == ["Huawei", "1234", "CELL_0"]
