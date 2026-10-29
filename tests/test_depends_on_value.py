"""Tests for ``key=value`` depends_on conditions on select fields.

A value condition holds while the select's posted value — or, for a foreign key
select, the label of the row it points at — matches. Matching by label lets a
view say "show this for the FortiGate-50G-5G model" without hard-coding an id
that differs between environments.
"""

import os

# Must be set before importing fasthx_admin.auth (it reads the env at import).
os.environ["AUTH_DISABLED"] = "1"

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from sqlalchemy.pool import StaticPool

from fasthx_admin import Admin, CRUDView
from fasthx_admin.crud import _depends_on_holds, _normalize_depends_on
from fasthx_admin.database import Base, get_db, init_db


class HwModel(Base):
    __tablename__ = "hw_model"
    id = Column(Integer, primary_key=True)
    model = Column(String)

    def __str__(self):
        return self.model


class Edge(Base):
    __tablename__ = "edge"
    id = Column(Integer, primary_key=True)
    hw_model_id = Column(Integer, ForeignKey("hw_model.id"), nullable=True)
    # FK targets reach _model_registry through a relationship, as in real models.
    hw_model = relationship(HwModel)
    tier = Column(String, nullable=True)
    # Shown only for the 5G model, matched by label.
    sim1 = Column(String, nullable=True)
    # Shown for anything but the 5G model.
    wired_uplink = Column(String, nullable=True)
    # Shown for either static tier, matched by value.
    support_contact = Column(String, nullable=True)


class EdgeView(CRUDView):
    model = Edge
    name = "edge"
    form_columns = ["hw_model_id", "tier", "sim1", "wired_uplink", "support_contact"]
    form_widget_overrides = {
        "tier": {"type": "select", "choices": [("gold", "Gold"), ("silver", "Silver"), ("bronze", "Bronze")]},
        "sim1": {"depends_on": "hw_model_id=FortiGate-50G-5G"},
        "wired_uplink": {"depends_on": "!hw_model_id=FortiGate-50G-5G"},
        "support_contact": {"depends_on": "tier=gold|silver"},
    }


@pytest.fixture()
def client():
    engine = init_db(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # single shared in-memory connection
    )
    Base.metadata.create_all(engine)
    db = next(get_db())
    db.add_all([HwModel(id=7, model="FortiGate-50G-5G"), HwModel(id=8, model="FortiGate-60F")])
    db.commit()
    db.close()

    app = FastAPI()
    admin = Admin(app)
    admin.add_view(EdgeView)
    yield TestClient(app)

    Base.metadata.drop_all(engine)


def _seed(**kwargs):
    db = next(get_db())
    db.add(Edge(id=1, **kwargs))
    db.commit()
    db.close()


def _reload():
    db = next(get_db())
    try:
        return db.query(Edge).get(1)
    finally:
        db.close()


def _field(dep):
    field = {"key": "f", "depends_on": dep}
    _normalize_depends_on(field)
    return field


def test_value_condition_matches_the_posted_value():
    field = _field("tier=gold")
    assert _depends_on_holds(field, {"tier": "gold"})
    assert not _depends_on_holds(field, {"tier": "bronze"})
    assert not _depends_on_holds(field, {})


def test_value_condition_accepts_any_listed_value():
    field = _field("tier=gold|silver")
    assert _depends_on_holds(field, {"tier": "silver"})
    assert not _depends_on_holds(field, {"tier": "bronze"})


def test_value_condition_matches_a_label():
    field = _field("hw_model_id=FortiGate-50G-5G")
    assert _depends_on_holds(field, {"hw_model_id": "7"}, {"hw_model_id": "FortiGate-50G-5G"})
    assert not _depends_on_holds(field, {"hw_model_id": "8"}, {"hw_model_id": "FortiGate-60F"})


def test_negated_value_condition_and_mixing_with_checkboxes():
    assert _depends_on_holds(_field("!tier=gold"), {"tier": "bronze"})
    field = _field(["is_ha", "tier=gold"])
    assert _depends_on_holds(field, {"is_ha": "on", "tier": "gold"})
    assert not _depends_on_holds(field, {"tier": "gold"})


def test_value_condition_renders_collapsed_unless_negated():
    assert _field("tier=gold")["depends_on_collapsed"] is True
    assert _field("!tier=gold")["depends_on_collapsed"] is False


def test_fk_select_matched_by_label_keeps_its_field(client):
    client.post("/edge/create", data={"hw_model_id": "7", "sim1": "ATT", "wired_uplink": "wan1"})
    db = next(get_db())
    edge = db.query(Edge).order_by(Edge.id.desc()).first()
    db.close()
    assert edge.sim1 == "ATT", "visible for the 5G model"
    assert edge.wired_uplink is None, "hidden for the 5G model, so cleared"


def test_switching_model_clears_the_field_it_hides(client):
    _seed(hw_model_id=7, sim1="ATT")
    client.post("/edge/1/edit", data={"hw_model_id": "8", "sim1": "ATT", "wired_uplink": "wan1"})
    edge = _reload()
    assert edge.sim1 is None, "5G-only field cleared once another model is picked"
    assert edge.wired_uplink == "wan1"


def test_static_choices_match_by_value_or_label(client):
    _seed()
    client.post("/edge/1/edit", data={"tier": "silver", "support_contact": "noc"})
    assert _reload().support_contact == "noc"
    client.post("/edge/1/edit", data={"tier": "bronze", "support_contact": "noc"})
    assert _reload().support_contact is None


def test_form_renders_the_condition_for_the_browser(client):
    html = client.get("/edge/create").text
    assert 'data-depends-on="hw_model_id=FortiGate-50G-5G"' in html
    assert 'data-depends-on="!hw_model_id=FortiGate-50G-5G"' in html
