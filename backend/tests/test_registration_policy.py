"""Registration policy tests — who may register a new account. DB-free: the
user count, the config and the challenge store are replaced by fakes."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import create_app  # noqa: E402
from app.auth import routes  # noqa: E402
from app.config import Config  # noqa: E402


def _client(monkeypatch, *, users, invite="", allow_open=False):
    cfg = Config()
    cfg.REGISTRATION_INVITE_CODE = invite
    cfg.ALLOW_OPEN_REGISTRATION = allow_open
    monkeypatch.setattr(routes, "get_config", lambda: cfg)
    monkeypatch.setattr(routes, "_household_count", lambda: users)
    monkeypatch.setattr(routes, "_store_challenge", lambda *a, **k: None)
    return create_app().test_client()


def _begin(client, **body):
    return client.post("/api/auth/register/begin", json={"display_name": "Ada", **body})


def test_first_account_can_register_without_invite(monkeypatch):
    assert _begin(_client(monkeypatch, users=0)).status_code == 200


def test_registration_is_closed_by_default_once_an_account_exists(monkeypatch):
    resp = _begin(_client(monkeypatch, users=1))
    assert resp.status_code == 403
    assert resp.get_json()["error"] == "registration is closed"


def test_invite_code_is_required_when_configured(monkeypatch):
    client = _client(monkeypatch, users=1, invite="family-code")
    assert _begin(client).status_code == 403
    assert _begin(client, invite_code="wrong").status_code == 403
    assert _begin(client, invite_code="family-code").status_code == 200


def test_invite_code_still_applies_when_open_registration_is_enabled(monkeypatch):
    client = _client(monkeypatch, users=1, invite="family-code", allow_open=True)
    assert _begin(client).status_code == 403
    assert _begin(client, invite_code="family-code").status_code == 200


def test_open_registration_must_be_enabled_explicitly(monkeypatch):
    assert _begin(_client(monkeypatch, users=1, allow_open=True)).status_code == 200


@pytest.mark.parametrize("raw,expected", [
    (None, False), ("", False), ("false", False), ("0", False), ("no", False),
    ("true", True), ("TRUE", True), ("1", True), ("yes", True), ("on", True),
])
def test_allow_open_registration_setting_defaults_to_off(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("ALLOW_OPEN_REGISTRATION", raising=False)
    else:
        monkeypatch.setenv("ALLOW_OPEN_REGISTRATION", raw)
    assert Config().ALLOW_OPEN_REGISTRATION is expected
