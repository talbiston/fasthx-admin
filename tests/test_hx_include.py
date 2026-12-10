"""Tests for the ``hx_include`` widget override on select fields.

A dependent dropdown refilled on ``"load, change"`` needs its own current value
sent along, so the endpoint can keep the saved choice selected on the edit page.
"""

import os

# Must be set before importing fasthx_admin.auth (it reads the env at import).
os.environ["AUTH_DISABLED"] = "1"

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, String
from sqlalchemy.pool import StaticPool

from fasthx_admin import Admin, CRUDView
from fasthx_admin.database import Base, init_db


class HxDevice(Base):
    __tablename__ = "hx_device"
    id = Column(Integer, primary_key=True)
    model = Column(String, nullable=True)
    firmware = Column(String, nullable=True)
    region = Column(String, nullable=True)
    site = Column(String, nullable=True)


class DeviceView(CRUDView):
    model = HxDevice
    name = "device"
    form_columns = ["model", "firmware", "region", "site"]
    form_widget_overrides = {
        "model": {
            "type": "select",
            "choices": [("a", "A")],
            "hx_get": "/api/firmware",
            "hx_target": "#firmware",
            "hx_trigger": "load, change",
            "hx_include": "this, #firmware",
        },
        "firmware": {"type": "select", "choices": [("1", "1")]},
        "region": {
            "type": "select",
            "choices": [("eu", "EU")],
            "hx_get": "/api/sites",
            "hx_target": "#site",
        },
        "site": {"type": "select", "choices": [("x", "X")], "hx_get": "/api/x", "hx_trigger": "load"},
    }


@pytest.fixture()
def html():
    engine = init_db("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = FastAPI()
    Admin(app).add_view(DeviceView)
    yield TestClient(app).get("/device/create").text
    Base.metadata.drop_all(engine)


def _select(html, key):
    start = html.index(f'<select name="{key}"')
    return html[start:html.index(">", start)]


def test_hx_include_overrides_the_default(html):
    assert 'hx-include="this, #firmware"' in _select(html, "model")


def test_default_includes_the_field_itself(html):
    assert 'hx-include="this"' in _select(html, "region")


def test_load_only_trigger_includes_nothing(html):
    assert "hx-include" not in _select(html, "site")
