"""The app starts empty: no demo rows, no simulated driver, no inventory."""
import pathlib

import pytest

import app.inventory
from app.drivers import REGISTRY

APP_DIR = pathlib.Path(__file__).resolve().parent.parent / "app"

LIST_ENDPOINTS = [
    "/api/devices",
    "/api/vlans",
    "/api/sites",
    "/api/activity",
    "/api/ports",
    "/api/messages",
    "/api/tool_results",
    "/api/approvals",
    "/api/vouchers",
]


def _app_files():
    for p in APP_DIR.rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            yield p


@pytest.mark.parametrize("path", LIST_ENDPOINTS)
def test_list_endpoint_is_empty(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text
    assert r.json() == []


@pytest.mark.parametrize("path", ["/api/overview", "/api/health"])
def test_summary_endpoints_answer(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text


def test_all_tables_empty(table_counts):
    counts = table_counts()
    expected = {
        "sites", "vlans", "devices", "ports", "messages",
        "tool_results", "approvals", "vouchers", "activity",
    }
    assert expected <= set(counts), counts
    assert all(v == 0 for v in counts.values()), counts


def test_seed_and_simulated_driver_removed():
    assert not (APP_DIR / "seed.py").exists()
    assert not (APP_DIR / "drivers" / "simulated.py").exists()


def test_no_simulat_text_in_app():
    hits = []
    for p in _app_files():
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        if "simulat" in text.lower():
            hits.append(str(p.relative_to(APP_DIR)))
    assert hits == [], hits


def test_registry_has_no_simulated_driver():
    assert "simulated" not in REGISTRY
    assert not any("simulat" in k.lower() for k in REGISTRY)


def test_no_inventory_means_no_devices(client):
    assert app.inventory.inventory_path() is None or not app.inventory.inventory_path().exists()
    with pytest.raises(app.inventory.InventoryError):
        app.inventory.load_inventory()
    r = client.get("/api/devices")
    assert r.status_code == 200
    assert r.json() == []
