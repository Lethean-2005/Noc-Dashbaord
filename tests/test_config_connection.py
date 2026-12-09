"""Connection URLs preserve reserved credential characters without contacting a server."""

import pytest
from sqlalchemy.engine import make_url
from app.config import Config, TestingConfig, _postgres_database_uri


@pytest.mark.parametrize(
    "username,password",
    [
        ("plain-user", "simple-password"),
        ("noc@company", "pa@ss:/?#%word"),
        ("noc/user:name", "contains space+and=signs"),
        ("noc", ""),
    ],
)
def test_postgres_credentials_round_trip(username, password):
    uri = _postgres_database_uri(username, password, "db.example.invalid", "5432", "nocdb")
    parsed = make_url(uri)
    assert parsed.username == username
    assert parsed.password == password
    assert parsed.host == "db.example.invalid"
    assert parsed.database == "nocdb"
    assert parsed.port == 5432


def test_postgres_ipv6_host_round_trip():
    parsed = make_url(_postgres_database_uri("noc", "test", "::1", 5432, "nocdb"))
    assert parsed.host == "::1"


def test_postgres_waits_are_bounded_and_tests_keep_sqlite_options():
    args = Config.SQLALCHEMY_ENGINE_OPTIONS["connect_args"]
    assert args["connect_timeout"] == Config.DB_CONNECT_TIMEOUT_SECONDS > 0
    assert args["options"] == f"-c statement_timeout={Config.DB_STATEMENT_TIMEOUT_SECONDS * 1000}"
    assert args["keepalives"] == 1
    assert args["keepalives_count"] > 0
    assert TestingConfig.SQLALCHEMY_ENGINE_OPTIONS == {}


@pytest.mark.parametrize("secret", [None, "", "   ", "change-me", " change-me "])
def test_production_rejects_missing_or_placeholder_session_key(monkeypatch, tmp_path, secret):
    import app as application
    from app.config import ProductionConfig

    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", secret)
    monkeypatch.setattr(
        application, "_register_extensions",
        lambda *_: pytest.fail("Production initialized with an unsafe session key"),
    )
    with pytest.raises(RuntimeError, match="private SECRET_KEY"):
        application.create_app("production", instance_path=str(tmp_path))


def test_production_accepts_configured_session_key(monkeypatch, tmp_path):
    import app as application
    from app.config import ProductionConfig

    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "test-only-session-key-for-isolated-test")
    monkeypatch.setattr(ProductionConfig, "SQLALCHEMY_DATABASE_URI", "sqlite:///:memory:")
    monkeypatch.setattr(ProductionConfig, "SQLALCHEMY_ENGINE_OPTIONS", {})
    app = application.create_app("production", instance_path=str(tmp_path))
    assert app.config["SECRET_KEY"] == "test-only-session-key-for-isolated-test"
    assert app.config["DEBUG"] is False
