"""Access rules for connections, shared titles and per-profile watch history.

DB-free: the resolved user and the database helpers are replaced by fakes, so
only the permission checks and the config handling of the routes are exercised."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import create_app  # noqa: E402
from app.api import _common, ingest  # noqa: E402
from app.auth import sessions  # noqa: E402

MEMBER = {"id": "u-member", "household_id": "h1", "is_admin": False,
          "permissions": {"catalog.read", "ingest.write", "mcp.use"}}
ADMIN = {"id": "u-admin", "household_id": "h1", "is_admin": True,
         "permissions": {"*", "catalog.read", "ingest.write"}}
HOUSEHOLD = ["u-admin", "u-member", "u-other"]

STORED = {"base_url": "http://plex.lan:32400", "token": "stored-token", "library_ids": ["1"]}


def _client(monkeypatch, user):
    # Build the app first: it imports every blueprint, and a module imported
    # while the resolver is replaced would keep the fake after the test.
    client = create_app().test_client()
    monkeypatch.setattr(sessions, "resolve_current_user", lambda: user)
    monkeypatch.setattr(_common, "query_all", lambda *a, **k: [{"id": i} for i in HOUSEHOLD])
    return client


@pytest.fixture
def store(monkeypatch):
    """A single stored Plex connection plus a record of every write."""
    writes = []
    monkeypatch.setattr(ingest, "query_one", lambda *a, **k: {
        "id": "c1", "name": "Plex", "config": dict(STORED), "adapter": "plex_api",
        "key": "plex", "provider_key": "plex", "ingest_type": "api"})
    monkeypatch.setattr(ingest, "execute", lambda sql, params=None: writes.append((sql, params)))
    monkeypatch.setattr(ingest, "prune_connection_libraries", lambda *a, **k: 0)
    monkeypatch.setattr(ingest, "clear_connection_events", lambda *a, **k: 0)
    return writes


# ── Connections are managed by admins ───────────────────────────────────────

@pytest.mark.parametrize("method,path,body", [
    ("post", "/api/connections", {"provider": "plex", "config": {}}),
    ("put", "/api/connections/c1", {"config": {"library_ids": ["2"]}}),
    ("post", "/api/connections/c1/clear", None),
    ("delete", "/api/connections/c1", None),
    ("post", "/api/connections/libraries", {"provider": "plex", "config": {}}),
    ("get", "/api/connections/c1/libraries", None),
    ("get", "/api/connections/c1/accounts", None),
    ("post", "/api/connections/c1/trakt-authorize", {"device_code": "d"}),
])
def test_member_cannot_manage_connections(monkeypatch, store, method, path, body):
    client = _client(monkeypatch, MEMBER)
    resp = getattr(client, method)(path, json=body) if body is not None else getattr(client, method)(path)
    assert resp.status_code == 403
    assert resp.get_json()["needs"] == "connections.manage"
    assert store == []


def test_admin_can_change_library_selection_without_resending_secret(monkeypatch, store):
    resp = _client(monkeypatch, ADMIN).put("/api/connections/c1",
                                           json={"config": {"library_ids": ["2"]}})
    assert resp.status_code == 200
    (_sql, params), = store
    assert '"token": "stored-token"' in params[1]
    assert '"library_ids": ["2"]' in params[1]


def test_changing_the_address_requires_the_secret_again(monkeypatch, store):
    resp = _client(monkeypatch, ADMIN).put(
        "/api/connections/c1", json={"config": {"base_url": "http://other.lan:32400"}})
    assert resp.status_code == 400
    assert resp.get_json()["fields"] == ["token"]
    assert store == []


def test_changing_the_address_with_a_new_secret_is_saved(monkeypatch, store):
    resp = _client(monkeypatch, ADMIN).put(
        "/api/connections/c1",
        json={"config": {"base_url": "http://other.lan:32400", "token": "new-token"}})
    assert resp.status_code == 200
    (_sql, params), = store
    assert "http://other.lan:32400" in params[1]
    assert "new-token" in params[1]
    assert "stored-token" not in params[1]


def test_resending_the_same_address_keeps_the_stored_secret(monkeypatch, store):
    resp = _client(monkeypatch, ADMIN).put(
        "/api/connections/c1", json={"config": {"base_url": STORED["base_url"]}})
    assert resp.status_code == 200
    (_sql, params), = store
    assert "stored-token" in params[1]


def test_library_discovery_does_not_echo_upstream_errors(monkeypatch, store):
    class Boom:
        def list_libraries(self, config):
            raise RuntimeError("upstream said: internal-detail")

    monkeypatch.setattr(ingest, "get_adapter", lambda _key: Boom())
    client = _client(monkeypatch, ADMIN)
    for resp in (client.post("/api/connections/libraries", json={"provider": "plex", "config": {}}),
                 client.get("/api/connections/c1/libraries")):
        assert resp.status_code == 400
        assert "internal-detail" not in resp.get_data(as_text=True)


# ── Shared titles and other profiles' history ───────────────────────────────

def test_member_cannot_delete_a_shared_title(monkeypatch):
    called = []
    monkeypatch.setattr(ingest, "delete_title", lambda tid: called.append(tid) or {"status": "ok"})
    resp = _client(monkeypatch, MEMBER).delete("/api/titles/t1")
    assert resp.status_code == 403
    assert resp.get_json()["needs"] == "catalog.manage"
    assert called == []


def test_admin_can_delete_a_shared_title(monkeypatch):
    monkeypatch.setattr(ingest, "delete_title", lambda tid: {"status": "ok", "removed_events": 3})
    assert _client(monkeypatch, ADMIN).delete("/api/titles/t1").status_code == 200


@pytest.fixture
def removals(monkeypatch):
    seen = []
    monkeypatch.setattr(ingest, "delete_movie_watch",
                        lambda ids, *a: seen.append(list(ids)) or {"status": "ok"})
    monkeypatch.setattr(ingest, "delete_episode_watch",
                        lambda ids, *a: seen.append(list(ids)) or {"status": "ok"})
    return seen


@pytest.mark.parametrize("path", ["/api/titles/t1/watch", "/api/episodes/e1/watch"])
def test_member_removes_only_own_watch_history(monkeypatch, removals, path):
    client = _client(monkeypatch, MEMBER)
    assert client.delete(f"{path}?date=2026-01-02").status_code == 200
    assert client.delete(f"{path}?date=2026-01-02&profile=all").status_code == 200
    assert client.delete(f"{path}?date=2026-01-02&profile=u-member").status_code == 200
    assert removals == [["u-member"]] * 3


@pytest.mark.parametrize("path", ["/api/titles/t1/watch", "/api/episodes/e1/watch"])
def test_member_cannot_remove_another_profiles_watch_history(monkeypatch, removals, path):
    resp = _client(monkeypatch, MEMBER).delete(f"{path}?date=2026-01-02&profile=u-other")
    assert resp.status_code == 403
    assert resp.get_json()["needs"] == "catalog.manage"
    assert removals == []


@pytest.mark.parametrize("path", ["/api/titles/t1/watch", "/api/episodes/e1/watch"])
def test_admin_keeps_household_wide_removal(monkeypatch, removals, path):
    client = _client(monkeypatch, ADMIN)
    assert client.delete(f"{path}?date=2026-01-02").status_code == 200
    assert client.delete(f"{path}?date=2026-01-02&profile=u-other").status_code == 200
    assert removals == [HOUSEHOLD, ["u-other"]]
