"""Malformed navigation input must not turn a completed local action into a 500."""

import pytest
from app.routes.congestion_blacklist import _return_to


@pytest.mark.parametrize(
    "target",
    [
        "http://[",
        "/\n",
        "/\r\nLocation: https://example.com",
        "https://example.com/",
        "//example.com/",
    ],
)
def test_invalid_return_targets_fall_back(app, target):
    with app.test_request_context(
        "/alarms/congestion/exclude", method="POST", data={"return_to": target}
    ):
        assert _return_to() == "/congestion"


@pytest.mark.parametrize(
    "target", ["/", "/congestion?week=2026-12-07", "/drilldown?source=tct&alarm=CRC"]
)
def test_valid_local_return_targets_are_preserved(app, target):
    with app.test_request_context(
        "/alarms/congestion/exclude", method="POST", data={"return_to": target}
    ):
        assert _return_to() == target
