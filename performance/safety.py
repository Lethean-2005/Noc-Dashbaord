"""Explicit target checks. This module never reads the application's .env."""

import json
import os
import socket
from pathlib import Path
from urllib.parse import urlsplit

CONFIRMATION = "I_CONFIRM_ISOLATED_STAGING"


def validate_config(config, *, resolve=False):
    if os.environ.get("NOC_PERF_CONFIRM_STAGING") != CONFIRMATION:
        raise ValueError(
            "Set NOC_PERF_CONFIRM_STAGING=I_CONFIRM_ISOLATED_STAGING after verifying isolation"
        )
    if (
        config.get("environment") != "staging"
        or config.get("safety", {}).get("databases_isolated") is not True
    ):
        raise ValueError("A verified staging environment and isolated databases are required")
    target = urlsplit(config.get("base_url", ""))
    if (
        target.scheme not in {"http", "https"}
        or not target.hostname
        or target.username
        or target.password
        or target.query
        or target.fragment
        or target.path not in {"", "/"}
    ):
        raise ValueError("base_url must be an HTTP(S) origin without credentials, path or query")
    if config["base_url"].rstrip("/") != os.environ.get("NOC_PERF_BASE_URL", "").rstrip("/"):
        raise ValueError("NOC_PERF_BASE_URL must exactly match the staging origin")
    allowed = {x.casefold() for x in config["safety"].get("allowed_hosts", [])}
    denied = {x.casefold() for x in config["safety"].get("production_hosts", [])}
    denied |= {"172.16.8.145", "172.16.101.185"}
    if target.hostname.casefold() not in allowed or target.hostname.casefold() in denied:
        raise ValueError("Target host is not staging-allowlisted or is a protected production host")
    if resolve:
        addresses = {r[4][0] for r in socket.getaddrinfo(target.hostname, target.port or 80)}
        if addresses & denied:
            raise ValueError("Staging name resolves to a protected production address")
    for endpoint in config.get("endpoints", []):
        path = endpoint.get("path", "")
        if (
            not path.startswith("/")
            or path.startswith("//")
            or "\\" in path
            or urlsplit(path).scheme
        ):
            raise ValueError("Endpoint paths must stay on the staging origin")
    if config.get("poll_seconds", 0) <= 0 or not config.get("endpoints"):
        raise ValueError("A positive polling period and real endpoints are required")
    return config


def load_config(path):
    return validate_config(json.loads(Path(path).read_text(encoding="utf-8")), resolve=True)


def http_session():
    import requests

    session = requests.Session()
    session.trust_env = False
    token = os.environ.get("NOC_PERF_TOKEN")
    if token:
        session.headers["Authorization"] = "Bearer " + token
    cookie = os.environ.get("NOC_PERF_COOKIE")
    if cookie:
        from http.cookies import SimpleCookie

        parsed = SimpleCookie()
        parsed.load(cookie)
        for name, value in parsed.items():
            session.cookies.set(name, value.value)
    return session


def postgres_connect(config):
    import psycopg2
    from psycopg2.extensions import parse_dsn

    spec = config["postgres"]
    dsn = os.environ.get(spec["dsn_env"], "")
    if not dsn:
        raise ValueError("Set the dedicated staging DSN environment variable")
    parsed = parse_dsn(dsn)
    if (
        parsed.get("host") != spec["expected_host"]
        or parsed.get("dbname") != spec["expected_database"]
        or "," in parsed.get("host", "")
    ):
        raise ValueError("DSN does not match the verified staging database")
    denied = set(config["safety"].get("production_hosts", [])) | {"172.16.8.145", "172.16.101.185"}
    if parsed["host"] in denied:
        raise ValueError("Protected production database host")
    if {
        r[4][0] for r in socket.getaddrinfo(parsed["host"], int(parsed.get("port", 5432)))
    } & denied:
        raise ValueError("Database name resolves to production")
    conn = psycopg2.connect(
        dsn, connect_timeout=5, options="-c statement_timeout=30000 -c application_name=noc_perf"
    )
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        if cur.fetchone()[0] != spec["expected_database"]:
            conn.close()
            raise ValueError("Unexpected database after connecting")
    return conn
