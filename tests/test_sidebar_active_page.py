"""Tests for marking the current page's link in the sidebar.

base.html marks a link only when ``active_page`` equals its name; Admin fills it
in from the request path when a page passes nothing or a value that names no link.
"""

import os
import re

# Must be set before importing fasthx_admin.auth (it reads the env at import).
os.environ["AUTH_DISABLED"] = "1"

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, String
from sqlalchemy.pool import StaticPool

from fasthx_admin import Admin, CRUDView
from fasthx_admin.crud import _resolve_active_page
from fasthx_admin.database import Base, init_db


class Gadget(Base):
    __tablename__ = "sidebar_gadget"
    id = Column(Integer, primary_key=True)
    name = Column(String)


class GadgetView(CRUDView):
    model = Gadget
    name = "gadget"
    display_name = "Gadgets"
    category = "Things"


NAV = {
    "Things": [
        {"name": "gadget", "url": "/gadget"},
        {"name": "gadget-reports", "url": "/gadget/reports"},
        {"name": "ipcalc", "url": "/ipcalc?mode=v4"},
    ],
    None: [{"name": "home-link", "url": "/"}],
}


@pytest.mark.parametrize(
    "active_page, path, expected",
    [
        (None, "/gadget", "gadget"),
        ("", "/gadget/12/edit", "gadget"),
        (None, "/gadget/", "gadget"),
        (None, "/gadget/reports/2026", "gadget-reports"),  # longest prefix wins
        (None, "/gadgetx", ""),  # a prefix must end at a path segment
        (None, "/ipcalc", "ipcalc"),  # query string in the link's URL is ignored
        ("IP Calculator", "/ipcalc", "ipcalc"),  # a display name is not a link name
        ("gadget-reports", "/elsewhere", "gadget-reports"),  # a valid name is kept
        ("dashboard", "/dashboard", "dashboard"),
        ("custom", "/unknown", "custom"),  # nothing matches: keep what was passed
        (None, "/unknown", ""),
    ],
)
def test_resolve_active_page(active_page, path, expected):
    assert _resolve_active_page(active_page, path, NAV) == expected


@pytest.fixture()
def client():
    engine = init_db("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    app = FastAPI()
    admin = Admin(app)
    admin.add_view(GadgetView)
    admin.add_link("tool", "/tool", "Tool", category="Tools")

    @app.get("/tool")
    async def tool_page(request: Request):
        return admin.templates.TemplateResponse("base.html", {"request": request})

    @app.get("/tool/named")
    async def tool_page_named(request: Request):
        return admin.templates.TemplateResponse("base.html", {"request": request, "active_page": "Tool"})

    yield TestClient(app)
    Base.metadata.drop_all(engine)


def _active_links(html: str) -> list:
    return re.findall(r'<a href="([^"]+)" class="sidebar-link active">', html)


@pytest.mark.parametrize(
    "url, expected",
    [
        ("/gadget", ["/gadget"]),
        ("/gadget/create", ["/gadget"]),
        ("/tool", ["/tool"]),
        ("/tool/named", ["/tool"]),
    ],
)
def test_sidebar_marks_the_current_page(client, url, expected):
    resp = client.get(url)
    assert resp.status_code == 200
    assert _active_links(resp.text) == expected
