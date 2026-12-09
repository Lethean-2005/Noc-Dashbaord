"""Incident selection, duplicate prevention and delivery policy; all HTTP is mocked."""

from types import SimpleNamespace

import pytest

from app.background import configured_jobs, _validate_scheduler_offsets
from app.database.cache import init_cache_db
from app.repositories.incident.incident_site_incwo_repository import IncidentSiteIncwoRepository
from app.services.incident import incident_site_incwo_service as service


def row(count=3, orders=None, **extra):
    return dict(
        incident_id="INC-TEST",
        incident_status="in_progress",
        incident_category="site_down",
        site_codes=[str(1000 + i) for i in range(count)],
        affected_site_count=count,
        inc_wo_ids=["WO-TEST"] if orders is None else orders,
        **extra,
    )


@pytest.mark.parametrize(
    "count,eligible", [(0, False), (2, False), (3, True), (16, True), (17, False)]
)
def test_site_boundaries(count, eligible):
    assert (service.build_payload(row(count)) is not None) is eligible


@pytest.mark.parametrize("orders", [[], [""], ["  ", None]])
def test_without_real_wo_never_qualifies(orders):
    assert service.build_payload(row(orders=orders)) is None


def test_count_distinct_sites_and_deduplicate_orders():
    source = row()
    source["site_codes"] += ["1000", " 1001 ", None, ""]
    source["inc_wo_ids"] = ["WO-A", "WO-A", " WO-B "]
    payload = service.build_payload(source)
    assert payload["affected_site_count"] == 3
    assert payload["inc_wo_ids"] == ["WO-A", "WO-B"]
    assert payload["inc_wo_count"] == 2
    summary = payload["attachments"][0]["content"]["body"][0]["text"]
    assert "Number of linked INC-WOs: 2" in summary
    assert "WO-A" not in summary
    assert payload["incident_id"] == "INC-TEST"
    assert payload["type"] == "message"
    assert payload["attachments"][0]["contentType"] == "application/vnd.microsoft.card.adaptive"


def test_inconsistent_source_count_fails_closed():
    source = row()
    source["affected_site_count"] = 4
    with pytest.raises(ValueError):
        service.build_payload(source)


@pytest.mark.parametrize("status", ["closed", "resolved", None])
def test_inactive_incidents_do_not_send(status):
    source = row()
    source["incident_status"] = status
    assert service.build_payload(source) is None


@pytest.fixture
def enabled(app):
    app.config.update(
        INCIDENT_SITE_INCWO_ENABLED=True,
        INCIDENT_SITE_INCWO_WEBHOOK_URL="https://example.invalid/invoke?sig=secret-test",
        INCIDENT_SITE_INCWO_INTERVAL_SECONDS=300,
        NOTIFICATIONS_ENABLED=True,
    )
    return app


def test_disabled_notifications_skip_source_and_delivery(app):
    app.config.update(NOTIFICATIONS_ENABLED=False, INCIDENT_SITE_INCWO_ENABLED=True)
    repo = SimpleNamespace(
        candidates=lambda: pytest.fail("Source queried with notifications disabled")
    )
    assert service.check_and_send(repo, lambda *_: pytest.fail("Unexpected post")) == 0


def test_once_per_incident_and_ledger_survives_initialization(enabled, monkeypatch):
    repo = IncidentSiteIncwoRepository()
    monkeypatch.setattr(repo, "candidates", lambda: [row(), row()])
    sent = []

    def post(url, payload):
        sent.append(payload)
        return SimpleNamespace(status=202)

    assert service.check_and_send(repo, post) == 1
    init_cache_db()
    assert service.check_and_send(repo, post) == 0
    assert len(sent) == 1
    assert sent[0]["incident_id"] == "INC-TEST"


@pytest.mark.parametrize("result", [400, 429, 500, "timeout"])
def test_failed_or_uncertain_outcome_not_blindly_retried(enabled, monkeypatch, caplog, result):
    repo = IncidentSiteIncwoRepository()
    monkeypatch.setattr(repo, "candidates", lambda: [row()])
    calls = []

    def post(url, payload):
        calls.append(payload)
        if result == "timeout":
            raise TimeoutError(url)
        return SimpleNamespace(status=result)

    with pytest.raises(RuntimeError, match="review"):
        service.check_and_send(repo, post)
    assert service.check_and_send(repo, post) == 0
    assert len(calls) == 1
    assert "secret-test" not in caplog.text


def test_wo_added_later_can_qualify(enabled, monkeypatch):
    repo = IncidentSiteIncwoRepository()
    source = [row(orders=[])]
    monkeypatch.setattr(repo, "candidates", lambda: source)
    posts = []

    def post(url, payload):
        posts.append(payload)
        return SimpleNamespace(status=202)

    assert service.check_and_send(repo, post) == 0
    source[:] = [row()]
    assert service.check_and_send(repo, post) == 1
    assert len(posts) == 1


def test_worker_registration_respects_both_switches():
    module = "app.services.incident.incident_site_incwo_scheduler"
    config = {
        "NOTIFICATIONS_ENABLED": True,
        "INCIDENT_SITE_INCWO_ENABLED": True,
        "INCIDENT_SITE_INCWO_WEBHOOK_URL": "https://example.invalid",
    }
    assert (module, "INCIDENT_SITE_INCWO_INTERVAL_SECONDS") in configured_jobs(config)
    for key in [
        "NOTIFICATIONS_ENABLED",
        "INCIDENT_SITE_INCWO_ENABLED",
        "INCIDENT_SITE_INCWO_WEBHOOK_URL",
    ]:
        assert all(m != module for m, _ in configured_jobs(dict(config, **{key: False})))
    _validate_scheduler_offsets()


def test_transport_does_not_retry_or_redirect(monkeypatch):
    captured = {}

    def request(*args, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(status=202)

    monkeypatch.setattr(service, "_pool", lambda: SimpleNamespace(request=request))
    service.post_payload("https://example.invalid", service.build_payload(row()))
    assert captured["retries"] is False
    assert captured["redirect"] is False


@pytest.mark.parametrize("count", [3, 16])
def test_excel_is_real_workbook_with_every_distinct_site(count):
    import base64
    from io import BytesIO
    from openpyxl import load_workbook

    payload = service.build_payload(row(count))
    assert payload["excel_file_name"] == "IncidentSites_INC-TEST.xlsx"
    workbook = load_workbook(BytesIO(base64.b64decode(payload["excel_base64"], validate=True)))
    sheet = workbook["Affected Sites"]
    assert sheet.max_row == count + 1
    assert sheet.max_column == 11
    assert [sheet.cell(i, 3).value for i in range(2, count + 2)] == payload["site_codes"]
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref is None
    assert sheet["A1"].font.name == "Huawei Sans"
    assert sheet["A1"].font.bold is False
    assert not sheet["A2"].alignment.wrap_text
    assert sheet.row_dimensions[2].height == 20
    assert all(tab.auto_filter.ref is None for tab in workbook)
    assert workbook["Incident Summary"]["B2"].value == payload["incident_id"]
    workbook.close()


def test_excel_preserves_leading_zeros_and_prevents_formula_values():
    import base64
    from io import BytesIO
    from openpyxl import load_workbook

    source = row()
    source.update(
        incident_id="=unsafe/incident", site_codes=["0012", "0023", "=1+1"], inc_wo_ids=["=BAD()"]
    )
    payload = service.build_payload(source)
    assert "/" not in payload["excel_file_name"]
    workbook = load_workbook(BytesIO(base64.b64decode(payload["excel_base64"])))
    sheet = workbook["Affected Sites"]
    assert sheet["C2"].value == "0012"
    for cells in sheet:
        assert all(cell.data_type != "f" for cell in cells)
    assert workbook["Incident Summary"]["B2"].value == "=unsafe/incident"
    workbook.close()


def test_work_order_only_appears_at_its_assigned_site():
    source = row()
    source["work_orders"] = [
        {"wo_id": "WO-TEST", "site_numeric_id": 11, "site_code": "1001", "wo_status": "assigned"}
    ]
    source["site_names"] = {"1000": "Site A", "1001": "Site B", "1002": "Site C"}
    payload = service.build_payload(source)
    pairs = [(r["site_code"], r["wo_id"]) for r in payload["site_work_orders"]]
    assert pairs == [("1000", ""), ("1001", "WO-TEST"), ("1002", "")]
    assert payload["other_linked_inc_wos"] == []
    assert payload["affected_site_count"] == 3


def test_multiple_work_orders_per_site_do_not_increase_affected_site_count():
    source = row(orders=["WO-A", "WO-B", "WO-C"])
    source["work_orders"] = [
        {"wo_id": "WO-A", "site_numeric_id": 10, "site_code": "1000"},
        {"wo_id": "WO-B", "site_numeric_id": 10, "site_code": "1000"},
        {"wo_id": "WO-C", "site_numeric_id": 12, "site_code": "1002"},
        {"wo_id": "WO-C", "site_numeric_id": 12, "site_code": "1002"},
    ]
    payload = service.build_payload(source)
    assert len(payload["site_work_orders"]) == 4
    assert payload["affected_site_count"] == 3
    assert [(r["site_code"], r["wo_id"]) for r in payload["site_work_orders"]] == [
        ("1000", "WO-A"),
        ("1000", "WO-B"),
        ("1001", ""),
        ("1002", "WO-C"),
    ]


@pytest.mark.parametrize(
    "assignment,reason",
    [
        ({"site_code": None, "site_numeric_id": None}, "No site assigned"),
        (
            {"site_code": None, "site_numeric_id": 99},
            "Assigned site reference could not be resolved",
        ),
        (
            {"site_code": "9999", "site_numeric_id": 99},
            "Assigned site is outside the affected-site list",
        ),
    ],
)
def test_unmapped_orders_kept_separately(assignment, reason):
    source = row()
    source["work_orders"] = [dict(assignment, wo_id="WO-TEST")]
    payload = service.build_payload(source)
    assert all(not r["wo_id"] for r in payload["site_work_orders"])
    assert payload["other_linked_inc_wos"][0]["wo_id"] == "WO-TEST"
    assert payload["other_linked_inc_wos"][0]["reason"] == reason


def test_missing_assignment_never_invents_a_site():
    payload = service.build_payload(row())
    assert all(not r["wo_id"] for r in payload["site_work_orders"])
    assert payload["other_linked_inc_wos"][0]["reason"] == "Site relationship not provided"


def test_changed_source_links_fail_before_delivery_claim(enabled, monkeypatch):
    source = row()
    source["work_orders"] = []
    repo = SimpleNamespace(
        candidates=lambda: [source], claim=lambda *_: pytest.fail("Claimed inconsistent source")
    )
    with pytest.raises(ValueError, match="changed"):
        service.check_and_send(repo, lambda *_: pytest.fail("Posted inconsistent source"))


def test_conflicting_site_assignments_fail_closed():
    source = row()
    source["work_orders"] = [
        {"wo_id": "WO-TEST", "site_numeric_id": 10, "site_code": "1000"},
        {"wo_id": "WO-TEST", "site_numeric_id": 11, "site_code": "1001"},
    ]
    with pytest.raises(ValueError, match="conflicting"):
        service.build_payload(source)


def test_excel_separates_unassigned_orders_and_preserves_each_site():
    import base64
    from io import BytesIO
    from openpyxl import load_workbook

    source = row(orders=["WO-A", "WO-B", "WO-C"])
    source["work_orders"] = [
        {"wo_id": "WO-A", "site_numeric_id": 10, "site_code": "1000"},
        {"wo_id": "WO-B", "site_numeric_id": 10, "site_code": "1000"},
        {"wo_id": "WO-C", "site_numeric_id": None, "site_code": None},
    ]
    payload = service.build_payload(source)
    wb = load_workbook(BytesIO(base64.b64decode(payload["excel_base64"])))
    sheet = wb["Affected Sites"]
    pairs = [(r[2].value, r[3].value) for r in list(sheet)[1:]]
    assert pairs == [
        ("1000", "WO-A"),
        ("1000", "WO-B"),
        ("1001", None),
        ("1002", None),
    ]
    assert wb["Other Linked INC-WOs"]["C2"].value == "WO-C"
    assert wb["Other Linked INC-WOs"]["G2"].value == "No site assigned"
    assert wb["Incident Summary"]["B3"].value == 3
    assert wb["Incident Summary"]["B4"].value == 3
    assert wb["Incident Summary"]["B5"].value == 1
    wb.close()


def test_repository_batches_queries_and_keeps_incidents_separate(monkeypatch):
    from app.repositories.incident import incident_site_incwo_repository as module

    calls = []

    def query(domain, name, **params):
        calls.append((name, params))
        if name == "eligible_incidents":
            return [
                dict(incident_numeric_id=1, site_codes=["1000"]),
                dict(incident_numeric_id=2, site_codes=["2000"]),
            ]
        if name == "work_order_sites":
            return [
                dict(incident_numeric_id=1, wo_id="WO-1", site_code="1000"),
                dict(incident_numeric_id=2, wo_id="WO-2", site_code="2000"),
            ]
        return [
            dict(site_code="1000", site_name="Site A"),
            dict(site_code="2000", site_name="Site B"),
        ]

    monkeypatch.setattr(module, "run_query", query)
    results = module.IncidentSiteIncwoRepository().candidates()
    assert len(calls) == 3
    assert calls[1][1] == {"incident_ids": [1, 2]}
    assert calls[2][1] == {"site_codes": ["1000", "2000"]}
    assert [r["wo_id"] for r in results[0]["work_orders"]] == ["WO-1"]
    assert [r["wo_id"] for r in results[1]["work_orders"]] == ["WO-2"]
    assert results[0]["site_names"] == {"1000": "Site A"}


def test_empty_candidates_need_no_extra_source_query(monkeypatch):
    from app.repositories.incident import incident_site_incwo_repository as module

    calls = []

    def query(domain, name, **params):
        calls.append(name)
        return []

    monkeypatch.setattr(module, "run_query", query)
    assert module.IncidentSiteIncwoRepository().candidates() == []
    assert calls == ["eligible_incidents"]


@pytest.mark.parametrize("category", ["power", "bss_hardware", "customer_complaint", "", None])
def test_only_site_down_category_qualifies(category):
    source = row()
    source["incident_category"] = category
    assert service.build_payload(source) is None


def test_missing_category_fails_closed():
    source = row()
    del source["incident_category"]
    assert service.build_payload(source) is None


def test_site_down_category_is_in_payload():
    assert service.build_payload(row())["incident_category"] == "site_down"


def test_requested_excel_columns_and_database_site_details():
    import base64
    from io import BytesIO
    from openpyxl import load_workbook

    source = row()
    source["work_orders"] = [{"wo_id": "WO-TEST", "site_code": "1000", "site_numeric_id": 1}]
    source["site_details"] = {
        "1000": {
            "site_name": "SITE-A",
            "province": "Province A",
            "district": "District A",
            "commune": "Commune A",
            "site_grade": "Gold",
            "vip": "VIP",
            "longitude": "104.123456",
            "latitude": "11.654321",
        }
    }
    payload = service.build_payload(source)
    workbook = load_workbook(BytesIO(base64.b64decode(payload["excel_base64"])))
    sheet = workbook["Affected Sites"]
    assert [c.value for c in sheet[1]] == [
        "N\u00ba",
        "SITE_NAME",
        "SITE_CODE",
        "INC_WOID",
        "PROVINCE",
        "DISTRICT",
        "COMMUNE",
        "SITE_GRADE",
        "VIP",
        "Longitute",
        "Latitute",
    ]
    assert [c.value for c in sheet[2]] == [
        1,
        "SITE-A",
        "1000",
        "WO-TEST",
        "Province A",
        "District A",
        "Commune A",
        "Gold",
        "VIP",
        104.123456,
        11.654321,
    ]
    assert sheet["J2"].data_type == "n"
    assert sheet["K2"].data_type == "n"
    assert sheet["B3"].value is None
    assert sheet["J3"].value is None
    workbook.close()


@pytest.mark.parametrize("longitude,latitude", [("bad", "NaN"), (999, 91), (float("inf"), None)])
def test_invalid_coordinates_are_blank_not_invented(longitude, latitude):
    import json

    source = row()
    source["site_details"] = {"1000": {"longitude": longitude, "latitude": latitude}}
    payload = service.build_payload(source)
    item = payload["site_work_orders"][0]
    assert item["longitude"] is None
    assert item["latitude"] is None
    json.dumps(payload, allow_nan=False)


def test_site_profile_text_cannot_be_excel_formula():
    import base64
    from io import BytesIO
    from openpyxl import load_workbook

    source = row()
    source["site_details"] = {"1000": {"site_name": "=BAD()", "province": "=1+1"}}
    payload = service.build_payload(source)
    workbook = load_workbook(BytesIO(base64.b64decode(payload["excel_base64"])))
    sheet = workbook["Affected Sites"]
    assert sheet["B2"].value == "=BAD()"
    assert sheet["B2"].data_type == "s"
    assert sheet["E2"].value == "=1+1"
    assert sheet["E2"].data_type == "s"
    workbook.close()


@pytest.mark.parametrize("status", ["resolved", "closed"])
def test_restored_template_is_explicit_test_only_and_never_normal_eligible(status):
    source = row()
    source.update(
        incident_status=status,
        source="alarms",
        occurred_at="2026-12-01 00:00:00",
        restored_at="2026-12-01 02:30:00",
        actual_root_cause="Power failure",
        resolution="Power restored",
        incident_numeric_id=123,
        site_details={"1000": {"province": "Takeo", "vip": "VIP", "hub_site": "hub-router"}},
    )
    assert service.build_payload(source) is None
    payload = service.build_restored_test_payload(source)
    assert payload["is_test"] is True
    assert payload["source_incident_id"] == source["incident_id"]
    assert payload["incident_id"].startswith("TEST-RESTORED-")
    assert payload["excel_file_name"].startswith("TEST_Restored_")
    assert "TEST ONLY" in payload["text"] and "Sites Restored" in payload["text"]
    assert "Outage Duration(DD:HH:MM): 00:02:30" in payload["text"]
    assert "01-Dec-2026 07:00" in payload["text"]
    assert "Power restored" in payload["text"]
    assert "24 hours" not in payload["text"]
    assert payload["affected_site_count"] == 3 and payload["inc_wo_count"] == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("restored_at", None),
        ("actual_root_cause", " "),
        ("resolution", ""),
        ("restored_at", "2026-11-30 00:00:00"),
        ("restored_at", "2099-01-01 00:00:00"),
    ],
)
def test_restored_test_waits_for_actual_time_root_cause_and_resolution(field, value):
    source = row()
    source.update(
        incident_status="closed",
        occurred_at="2026-12-01 00:00:00",
        restored_at="2026-12-01 02:30:00",
        actual_root_cause="Power failure",
        resolution="Fixed",
    )
    source[field] = value
    assert service.build_restored_test_payload(source) is None


def test_active_message_uses_site_down_style_without_age_requirement_and_escapes_fields():
    source = row()
    source.update(
        actual_root_cause='<img src=x onerror="bad()">',
        last_comments="Crew on site",
        occurred_at="2026-12-01 00:00:00",
    )
    payload = service.build_payload(source)
    assert payload["message_kind"] == "down"
    assert "3 Sites Down" in payload["text"]
    assert "Incident/Work Order Ref:" in payload["text"]
    assert "Number of linked INC-WOs: 1" in payload["text"]
    assert "Note:" not in payload["text"]
    assert "Current Status: In Progress" in payload["text"]
    assert "&lt;img" in payload["text"] and "<img" not in payload["text"]
    assert "24 hours" not in payload["text"]


@pytest.mark.parametrize(
    "extra",
    [
        {"cleared_alarm_received": True},
        {"restored_at": "2026-12-07 01:00:00"},
    ],
)
def test_active_ticket_with_cleared_alarm_is_not_a_new_down_notification(extra):
    source = row()
    source.update(extra)
    assert service.build_payload(source) is None


@pytest.mark.parametrize("note", [None, "", "   ", "Crew on site", "<b>literal</b>"])
def test_note_is_not_included_in_message(note):
    source = row()
    source["last_comments"] = note
    message = service.build_payload(source)["text"]
    assert "Note:" not in message
    assert "Crew on site" not in message
    assert "literal" not in message


@pytest.mark.parametrize("state", ["pending", "accepted", "review_required"])
def test_claimed_incidents_skip_expensive_source_enrichment(enabled, monkeypatch, state):
    from app.repositories.incident import incident_site_incwo_repository as module

    repo = IncidentSiteIncwoRepository()
    assert repo.claim("INC-TEST", "test-destination")
    if state != "pending":
        repo.finish("INC-TEST", state)
    queries = []

    def query(domain, name, **params):
        queries.append(name)
        assert name == "eligible_incidents", "Already claimed incident was enriched again"
        return [row()]

    monkeypatch.setattr(module, "run_query", query)
    assert repo.candidates() == []
    assert queries == ["eligible_incidents"]
    assert not repo.claim("INC-TEST", "another-destination")


def test_unclaimed_candidates_keep_new_incident_and_original_data(enabled):
    repo = IncidentSiteIncwoRepository()
    assert repo.claim("OLD", "destination")
    source = [dict(incident_id="OLD"), dict(incident_id="NEW", site_codes=["0012"])]
    result = repo._unclaimed(source)
    assert result == [source[1]]
    assert result[0] is source[1]
    assert len(source) == 2


@pytest.mark.parametrize("details,expected", [
    ({}, []),
    ({"1001": {"hub_site": " Hub-MW "}}, ["1001"]),
    ({"1002": {"hub_site": "Hub-Router"}, "1000": {"hub_site": "hub-mw"},
      "9999": {"hub_site": "Hub-MW"}}, ["1000", "1002"]),
    ({"1001": {"hub_site": "Not Hub"}}, []),
])
def test_alert_title_uses_one_confirmed_affected_hub(details, expected):
    payload = service.build_payload(row(site_details=details))
    assert payload["hub_site_codes"] == expected
    assert payload["hub_site_code"] == (expected[0] if expected else "")
    title = "3 Sites Down" + (f" ({expected[0]})" if expected else "")
    assert payload["text"].startswith(f"<b>{title}</b>")
    assert payload["incident_id"] == "INC-TEST"


def test_hub_title_preserves_leading_zeros():
    source = row(site_details={"0007": {"hub_site": "Hub-MW"}})
    source["site_codes"] = ["0007", "1001", "1002"]
    payload = service.build_payload(source)
    assert payload["hub_site_code"] == "0007"
    assert payload["text"].startswith("<b>3 Sites Down (0007)</b>")
