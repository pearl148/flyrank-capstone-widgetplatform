import os
import tempfile

# Test configuration: set BEFORE the app is imported (dotenv never overrides existing variables).
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["BASE_URL"] = "http://localhost:8000"
os.environ["GEO_DEV_IP_OVERRIDE"] = ""
os.environ["EMAIL_BACKOFF_SECONDS"] = "0"
os.environ["RATE_LIMIT_IP_MAX"] = "1000"
os.environ["RATE_LIMIT_WIDGET_MAX"] = "1000"
os.environ["EMAIL_FORCE_FAIL"] = "false"
os.environ.setdefault("GEO_A_URL", "http://localhost:9")
os.environ.setdefault("GEO_B_URL", "http://localhost:9")

import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel

from database import engine
from main import app
import ratelimit
import services


@pytest.fixture()
def client():
    SQLModel.metadata.create_all(engine)
    ratelimit.ip_limiter.hits.clear()
    ratelimit.widget_limiter.hits.clear()
    with TestClient(app) as c:
        yield c
    SQLModel.metadata.drop_all(engine)


def make_tenant(client, email):
    r = client.post("/signup", json={"company_name": "Co", "email": email, "password": "password123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


WIDGET = {
    "type": "signup_form",
    "title": "Join",
    "description": "d",
    "fields": {
        "fullName": {"type": "text", "label": "Name", "required": True},
        "email": {"type": "email", "label": "Email", "required": True},
    },
    "button_text": "Go",
    "display_options": {},
}


def make_widget(client, headers):
    r = client.post("/widgets", json=WIDGET, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()