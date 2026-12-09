"""Failed refreshes must not advance worker success timestamps."""

import threading
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from app.services.sync_status import CacheSyncError, total_synced_rows
from app.services.scheduler_utils import start_singleton_loop, join_scheduler_threads
from app.worker_runtime import WorkerRuntime
from flask import Flask


def test_empty_success_is_distinct_from_failure():
    assert total_synced_rows({"empty": 0, "populated": 3}) == 3
    with pytest.raises(CacheSyncError, match="missing"):
        total_synced_rows({"empty": 0, "missing": None})


def test_partial_alarm_failure_continues_other_sources():
    from app.services.alarm.alarm_sync_service import AlarmSyncService

    service = AlarmSyncService()
    service._sync_one = Mock(side_effect=[2, None, 0, 3])
    with pytest.raises(CacheSyncError):
        service.sync_all(strict=True)
    assert service._sync_one.call_count == 4
    service._sync_one = Mock(side_effect=[2, None, 0, 3])
    assert service.sync_all() == 5


def test_site_scheduler_marks_partial_failure_after_all_steps(app, monkeypatch):
    from app.services.site import site_scheduler

    service = SimpleNamespace(
        **{
            name: Mock(return_value=1)
            for name in (
                "sync",
                "sync_technology",
                "sync_ne_nms",
                "sync_ran_vendor",
                "sync_counterparty",
                "sync_ran_name",
            )
        }
    )
    service.sync_technology.return_value = None
    monkeypatch.setattr(site_scheduler, "SiteSyncService", lambda: service)
    captured = {}
    monkeypatch.setattr(
        site_scheduler,
        "start_singleton_loop",
        lambda app, work, *args, **kwargs: captured.update(work=work),
    )
    site_scheduler.start(app, 300)
    with pytest.raises(CacheSyncError, match="site_technology_cache"):
        captured["work"]()
    assert all(method.call_count == 1 for method in vars(service).values())


def test_incident_scheduler_reports_partial_failure_and_runs_every_step(app, monkeypatch):
    from app.services.incident import incident_scheduler

    service = Mock()
    names = (
        "sync_by_status",
        "sync_incident_closed_trend",
        "sync_incident_created_trend",
        "sync_inc_wo_by_status",
        "sync_inc_wo_site_down",
        "sync_inc_wo_category_power",
        "sync_inc_wo_resolved",
        "sync_inc_wo_all_resolved",
        "sync_incident_site_down",
        "sync_site_down_worklog",
        "sync_site_down_root_cause",
        "sync_site_down_duration_weekly",
        "sync_duration_weekly",
        "sync_response_time_weekly",
        "sync_response_time_details",
        "sync_resolution_time_weekly",
        "sync_resolution_time_details",
        "sync_sla_compliance_weekly",
        "sync_sla_compliance_details",
        "sync_vip_incident_status",
    )
    for name in names:
        getattr(service, name).return_value = 0
    service.sync_site_down_worklog.return_value = None
    policy = Mock()
    policy.sync.return_value = 1
    monkeypatch.setattr(incident_scheduler, "IncidentSyncService", lambda: service)
    monkeypatch.setattr(incident_scheduler, "SlaPolicySyncService", lambda: policy)
    captured = {}
    monkeypatch.setattr(
        incident_scheduler,
        "start_singleton_loop",
        lambda app, work, *args, **kwargs: captured.update(work=work),
    )
    incident_scheduler.start(app, 300)
    with pytest.raises(CacheSyncError, match="site_down_worklog"):
        captured["work"]()
    assert all(getattr(service, name).call_count == 1 for name in names)
    policy.sync.assert_called_once()
    order = [call[0] for call in service.method_calls]
    for live in ("sync_by_status", "sync_inc_wo_by_status", "sync_incident_site_down",
                 "sync_vip_incident_status"):
        assert order.index(live) < order.index("sync_incident_closed_trend")
        assert order.index(live) < order.index("sync_response_time_weekly")


def test_worker_records_failed_return_and_recovers(tmp_path):
    app = Flask(__name__, instance_path=str(tmp_path))
    app.config["PROCESS_ROLE"] = "worker"
    runtime = WorkerRuntime(app)
    first_done = threading.Event()
    continue_work = threading.Event()
    finished = threading.Event()
    calls = []

    def work():
        calls.append(1)
        if len(calls) == 1:
            first_done.set()
            return total_synced_rows({"source": None})
        continue_work.wait(2)
        finished.set()
        return total_synced_rows({"source": 0})

    thread = start_singleton_loop(app, work, 0.05, "audit-sync-failure", "test")
    try:
        assert first_done.wait(2)
        # Wait for the second cycle to block, leaving the first error visible.
        import time

        deadline = time.monotonic() + 2
        while (
            runtime.jobs["audit-sync-failure"].get("last_error") is None
            and time.monotonic() < deadline
        ):
            time.sleep(0.01)
        assert runtime.jobs["audit-sync-failure"]["last_error"] == "CacheSyncError"
        assert "last_success_at" not in runtime.jobs["audit-sync-failure"]
        continue_work.set()
        assert finished.wait(2)
    finally:
        app.extensions["scheduler_stop_event"].set()
        continue_work.set()
        thread.join(2)
    assert join_scheduler_threads(app, 1)
    assert runtime.jobs["audit-sync-failure"]["last_error"] is None
    assert runtime.jobs["audit-sync-failure"]["last_success_at"]


@pytest.mark.parametrize(
    "module_name,source_class",
    [
        ("app.services.ape_alarm.ape_alarm_scheduler", "ApeAlarmSyncService"),
        ("app.services.vip.vip_site_scheduler", "VipSiteSyncService"),
    ],
)
@pytest.mark.parametrize("source_result", [0, 3, None])
def test_vip_derives_after_source_success_including_empty_result(
    app,
    monkeypatch,
    module_name,
    source_class,
    source_result,
):
    import importlib

    module = importlib.import_module(module_name)
    calls = []

    def source_sync():
        calls.append("source committed")
        return source_result

    def derived_sync():
        calls.append("VIP rebuilt")
        return 0

    monkeypatch.setattr(module, source_class, lambda: SimpleNamespace(sync=source_sync))
    monkeypatch.setattr(module, "VipAlarmSyncService", lambda: SimpleNamespace(sync=derived_sync))
    captured = {}
    monkeypatch.setattr(
        module,
        "start_singleton_loop",
        lambda app, work, *args, **kwargs: captured.update(work=work),
    )
    module.start(app, 300)
    if source_result is None:
        with pytest.raises(CacheSyncError):
            captured["work"]()
        assert calls == ["source committed"]
    else:
        captured["work"]()
        assert calls == ["source committed", "VIP rebuilt"]


def test_site_master_refresh_reports_failed_vip_derivation(app, monkeypatch):
    from app.services.site import site_scheduler

    names = (
        "sync",
        "sync_technology",
        "sync_ne_nms",
        "sync_ran_vendor",
        "sync_counterparty",
        "sync_ran_name",
    )
    source = SimpleNamespace(**{name: Mock(return_value=0) for name in names})
    monkeypatch.setattr(site_scheduler, "SiteSyncService", lambda: source)
    monkeypatch.setattr(
        site_scheduler, "VipAlarmSyncService", lambda: SimpleNamespace(sync=lambda: None)
    )
    captured = {}
    monkeypatch.setattr(
        site_scheduler,
        "start_singleton_loop",
        lambda app, work, *args, **kwargs: captured.update(work=work),
    )
    site_scheduler.start(app, 300)
    with pytest.raises(CacheSyncError, match="vip_alarm_cache"):
        captured["work"]()
    assert all(getattr(source, name).call_count == 1 for name in names)


@pytest.mark.parametrize("site_result", [0, 1, None])
def test_site_classification_reaches_vip_before_auxiliary_lookups(app, monkeypatch, site_result):
    from app.services.site import site_scheduler

    order = []

    def step(name, result=0):
        def run():
            order.append(name)
            return result
        return run

    names = ("sync_technology", "sync_ne_nms", "sync_ran_vendor",
             "sync_counterparty", "sync_ran_name")
    source = SimpleNamespace(sync=step("site", site_result),
                             **{name: step(name) for name in names})
    monkeypatch.setattr(site_scheduler, "SiteSyncService", lambda: source)
    monkeypatch.setattr(site_scheduler, "VipAlarmSyncService",
                        lambda: SimpleNamespace(sync=step("vip")))
    captured = {}
    monkeypatch.setattr(site_scheduler, "start_singleton_loop",
                        lambda app, work, *a, **kw: captured.update(work=work))
    site_scheduler.start(app, 240)
    if site_result is None:
        with pytest.raises(CacheSyncError):
            captured["work"]()
        assert order == ["site", *names]
    else:
        captured["work"]()
        assert order == ["site", "vip", *names]
