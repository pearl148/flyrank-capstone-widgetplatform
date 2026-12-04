"""Acceptance tests mirroring the capstone's probes. Run with: pytest -q"""
import json

import pytest
from sqlmodel import Session, select

import config
import geo
import ratelimit
import services
from conftest import make_tenant, make_widget
from database import engine
from models import Submission

GOOD = {"fullName": "A B", "email": "a@b.com"}


def sub(client, public_id, data=None, **extra):
    headers = extra.pop("headers", {})
    body = {"widget_id": public_id, "data": data if data is not None else GOOD, **extra}
    return client.post("/submissions", json=body, headers=headers)


def count_rows():
    with Session(engine) as s:
        return len(s.exec(select(Submission)).all())


# ---------- widget management ----------

def test_auth_required(client):
    assert client.post("/widgets", json={}).status_code in (401, 403)
    r = client.post("/widgets", json={}, headers={"Authorization": "Bearer nonsense"})
    assert r.status_code == 401


def test_signup_login_and_duplicate(client):
    make_tenant(client, "a@x.com")
    assert client.post("/signup", json={"company_name": "C", "email": "a@x.com", "password": "password123"}).status_code == 409
    ok = client.post("/login", json={"email": "a@x.com", "password": "password123"})
    assert ok.status_code == 200
    bad_pw = client.post("/login", json={"email": "a@x.com", "password": "wrongwrong"})
    bad_user = client.post("/login", json={"email": "nobody@x.com", "password": "wrongwrong"})
    assert bad_pw.status_code == bad_user.status_code == 401
    assert bad_pw.json() == bad_user.json()  # no user enumeration


def test_tenant_isolation(client):
    a = make_tenant(client, "a@x.com")
    b = make_tenant(client, "b@x.com")
    w = make_widget(client, a)
    wid = w["id"]
    assert client.get(f"/widgets/{wid}", headers=b).status_code == 404
    assert client.put(f"/widgets/{wid}", json={"title": "x"}, headers=b).status_code == 404
    assert client.delete(f"/widgets/{wid}", headers=b).status_code == 404
    assert client.get("/widgets", headers=b).json() == []
    assert client.get(f"/widgets/{wid}", headers=a).json()["title"] == "Join"


def test_update_bumps_version_and_ignores_null(client):
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    r = client.put(f"/widgets/{w['id']}", json={"title": "New"}, headers=a)
    assert r.status_code == 200 and r.json()["title"] == "New" and r.json()["version"] == 2
    r = client.put(f"/widgets/{w['id']}", json={"title": None}, headers=a)
    assert r.status_code == 200 and r.json()["title"] == "New"
    assert client.put(f"/widgets/{w['id']}", json={"title": ""}, headers=a).status_code == 422


def test_delete_widget_removes_its_submissions(client):
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    assert sub(client, w["public_id"]).status_code == 201
    assert client.delete(f"/widgets/{w['id']}", headers=a).status_code == 204
    assert client.get(f"/widgets/{w['id']}", headers=a).status_code == 404
    assert count_rows() == 0


# ---------- delivery ----------

def test_embed_snippet_uses_public_id_and_versioned_bundle(client):
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    snippet = client.get(f"/widgets/{w['id']}/embed", headers=a).json()["snippet"]
    assert snippet == f'<script src="http://localhost:8000/widget.{config.BUNDLE_VERSION}.js?id={w["public_id"]}"></script>'


def test_public_config_is_minimal_and_cached(client):
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    r = client.get(f"/widgets/{w['public_id']}/config")
    assert r.status_code == 200
    assert set(r.json()) == {"public_id", "type", "title", "description", "fields", "button_text", "display_options", "version"}
    assert r.headers["cache-control"] == "public, max-age=60"
    assert client.get("/widgets/does-not-exist/config").status_code == 404


def test_bundle_is_versioned_and_immutable(client):
    r = client.get(f"/widget.{config.BUNDLE_VERSION}.js")
    assert r.status_code == 200
    assert "immutable" in r.headers["cache-control"] and "max-age=31536000" in r.headers["cache-control"]
    assert client.get("/widget.v999.js").status_code == 404
    assert client.get("/widget.evil.js").status_code == 404


# ---------- public submission API ----------

def test_cors_preflight_and_headers(client):
    r = client.options(
        "/submissions",
        headers={
            "Origin": "http://localhost:5500",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,idempotency-key",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "*"
    assert "idempotency-key" in r.headers["access-control-allow-headers"].lower()
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    r = client.post("/submissions", json={"widget_id": w["public_id"], "data": GOOD}, headers={"Origin": "http://localhost:5500"})
    assert r.headers["access-control-allow-origin"] == "*"


def test_valid_submission_stored_and_visible_in_dashboard(client):
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    r = sub(client, w["public_id"])
    assert r.status_code == 201 and set(r.json()) == {"id", "status"}
    page = client.get("/dashboard/submissions", headers=a).json()
    assert page["total"] == 1 and page["items"][0]["data"]["email"] == "a@b.com"
    assert "tenant_id" not in page["items"][0] and "ip_address" not in page["items"][0]


@pytest.mark.parametrize(
    "data",
    [
        {**GOOD, "extra": "x"},                      # unknown field
        {"email": "a@b.com"},                        # missing required
        {"fullName": "   ", "email": "a@b.com"},     # whitespace-only required
        {"fullName": "A", "email": "nope"},          # bad email
        {"fullName": "A", "email": 123},             # wrong type
    ],
)
def test_invalid_payloads_are_422_json(client, data):
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    r = sub(client, w["public_id"], data)
    assert r.status_code == 422 and "detail" in r.json()
    assert count_rows() == 0


def test_malformed_unknown_and_oversized(client):
    r = client.post("/submissions", content="{bad", headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert sub(client, "nope").status_code == 404
    big = json.dumps({"widget_id": "x", "data": {"a": "x" * 20000}})
    r = client.post("/submissions", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json() == {"detail": "Payload too large"}


# ---------- abuse protection ----------

def test_rate_limit_returns_429_and_service_stays_up(client, monkeypatch):
    monkeypatch.setattr(services, "ip_limiter", ratelimit.SlidingWindowLimiter(3, 60))
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    codes = [sub(client, w["public_id"]).status_code for _ in range(5)]
    assert codes == [201, 201, 201, 429, 429]
    r = sub(client, w["public_id"])
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    assert client.get("/health").status_code == 200
    assert client.get(f"/widgets/{w['public_id']}/config").status_code == 200


def test_per_widget_rate_limit(client, monkeypatch):
    monkeypatch.setattr(services, "widget_limiter", ratelimit.SlidingWindowLimiter(2, 60))
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    assert [sub(client, w["public_id"]).status_code for _ in range(3)] == [201, 201, 429]


def test_honeypot_drops_bots_but_accepts_humans(client):
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    bot = sub(client, w["public_id"], website="http://spam.example")
    assert bot.status_code == 201 and bot.json()["status"] == "stored" and bot.json()["id"] == 0
    assert count_rows() == 0
    human = sub(client, w["public_id"], website="")
    assert human.status_code == 201 and human.json()["id"] > 0
    assert count_rows() == 1


# ---------- idempotency ----------

def test_idempotency_key_replay_stores_once_and_emails_once(client, monkeypatch):
    sent = []
    import submissions
    monkeypatch.setattr(submissions, "send_confirmation", lambda *args: sent.append(args))
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    h = {"Idempotency-Key": "k1"}
    r1 = sub(client, w["public_id"], headers=h)
    r2 = sub(client, w["public_id"], headers=h)
    assert r1.json() == r2.json() and count_rows() == 1
    assert len(sent) == 1
    r3 = sub(client, w["public_id"], headers={"Idempotency-Key": "k2"})
    assert r3.json()["id"] != r1.json()["id"] and count_rows() == 2
    assert sub(client, w["public_id"], headers={"Idempotency-Key": "k" * 65}).status_code == 422


def test_idempotency_race_is_settled_by_the_database(client, monkeypatch):
    """Both requests pass the 'seen this key?' check; the unique constraint decides."""
    import repositories
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    first = sub(client, w["public_id"], headers={"Idempotency-Key": "race"})
    real_find = repositories.find_submission_by_key
    calls = {"n": 0}

    def blind_first_lookup(session, widget_id, key):
        calls["n"] += 1
        return None if calls["n"] == 1 else real_find(session, widget_id, key)

    monkeypatch.setattr(repositories, "find_submission_by_key", blind_first_lookup)
    second = sub(client, w["public_id"], headers={"Idempotency-Key": "race"})
    assert second.status_code == 201 and second.json()["id"] == first.json()["id"]
    assert count_rows() == 1


# ---------- enrichment fallback ----------

class FakeGeo:
    def __init__(self, country, city):
        self.country, self.city = country, city


def _provider(result):
    def fn(ip):
        if result is None:
            raise RuntimeError("provider down")
        return result
    return fn


def _last_row():
    with Session(engine) as s:
        return s.exec(select(Submission).order_by(Submission.id.desc())).first()


def test_geo_fallback_chain(client, monkeypatch):
    monkeypatch.setenv("GEO_DEV_IP_OVERRIDE", "8.8.8.8")
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)

    monkeypatch.setattr(geo, "PROVIDERS", [("A", _provider(FakeGeo("Land-A", "A-City"))), ("B", _provider(FakeGeo("Land-B", "B-City")))])
    assert sub(client, w["public_id"]).status_code == 201
    assert _last_row().country == "Land-A"

    monkeypatch.setattr(geo, "PROVIDERS", [("A", _provider(None)), ("B", _provider(FakeGeo("Land-B", "B-City")))])
    assert sub(client, w["public_id"]).status_code == 201
    assert _last_row().country == "Land-B"

    monkeypatch.setattr(geo, "PROVIDERS", [("A", _provider(None)), ("B", _provider(None))])
    r = sub(client, w["public_id"])
    assert r.status_code == 201
    row = _last_row()
    assert row.id == r.json()["id"] and row.country is None and row.city is None


# ---------- safe side effects ----------

def test_failing_email_does_not_block_submission(client, monkeypatch):
    monkeypatch.setenv("EMAIL_FORCE_FAIL", "true")
    a = make_tenant(client, "a@x.com")
    w = make_widget(client, a)
    r = sub(client, w["public_id"])
    assert r.status_code == 201 and count_rows() == 1


# ---------- dashboard ----------

def test_dashboard_tenant_scoping_pagination_and_stats(client):
    a = make_tenant(client, "a@x.com")
    b = make_tenant(client, "b@x.com")
    wa, wb = make_widget(client, a), make_widget(client, b)
    for _ in range(3):
        sub(client, wa["public_id"])
    sub(client, wb["public_id"])

    assert client.get("/dashboard/submissions", headers=a).json()["total"] == 3
    assert client.get("/dashboard/submissions", headers=b).json()["total"] == 1
    assert client.get(f"/dashboard/submissions?widget={wa['public_id']}", headers=b).status_code == 404
    page = client.get("/dashboard/submissions?limit=1&offset=1", headers=a).json()
    assert len(page["items"]) == 1 and page["total"] == 3
    assert client.get("/dashboard/submissions?limit=1000", headers=a).status_code == 422
    assert client.get("/dashboard/submissions").status_code in (401, 403)

    s = client.get("/dashboard/stats", headers=a).json()
    assert s["total"] == sum(w["count"] for w in s["by_widget"]) == sum(c["count"] for c in s["by_country"]) == 3
    assert s["by_country"] == [{"country": "Unknown", "count": 3}]
    assert client.get("/dashboard/stats", headers=b).json()["total"] == 1