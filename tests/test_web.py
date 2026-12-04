"""Web UI and the endpoints added for it: campaign graph, evidence lookup, live ingest."""

import json

import pytest
from fastapi.testclient import TestClient

from scamgraph.api import app
from scamgraph.config import SAMPLES_DIR
from scamgraph.service import get_campaigns, get_graph

client = TestClient(app)


@pytest.fixture
def fresh_graph():
    """Ingest changes the shared graph, so rebuild it before and after the test."""
    get_graph.cache_clear(); get_campaigns.cache_clear()
    yield
    get_graph.cache_clear(); get_campaigns.cache_clear()


def test_ui_and_vendored_graph_library_are_served():
    page = client.get("/")
    assert page.status_code == 200 and "app.js" in page.text
    for asset in ("/app.js", "/style.css", "/vendor/cytoscape.min.js"):
        assert client.get(asset).status_code == 200


def test_campaign_graph_only_contains_campaign_members():
    body = client.get("/api/campaigns/K1/graph").json()
    ids = {n["id"] for n in body["nodes"]}
    assert body["edges"] and all(e["source"] in ids and e["target"] in ids for e in body["edges"])
    assert all(e["relation"] != "mentions" for e in body["edges"])
    assert client.get("/api/campaigns/K99/graph").status_code == 404


def test_evidence_lookup():
    ev = client.get("/api/evidence/ev-00001").json()
    assert ev["id"] == "ev-00001" and ev["subject_value"] and ev["object_value"]
    assert client.get("/api/evidence/ev-99999").status_code == 404


def test_ingest_places_new_scam_site_and_keeps_shared_hosting_out(fresh_graph):
    sample = json.loads((SAMPLES_DIR / "ingest_example.json").read_text())
    body = {"indicators": sample["indicators"], "evidence": sample["evidence"]}
    result = client.post("/api/ingest", json=body).json()
    assert result["placed"]["kyc-verify-desk42.example"] == "K1"
    assert result["placed"]["sunrise-tuition-centre.example"] is None
    # the new site is now reachable by pivot, with no rebuild
    pivot = client.get("/api/pivot", params={"seed": "kyc-verify-desk42.example"}).json()
    assert pivot["links"]
    # sending the same records twice is refused
    assert client.post("/api/ingest", json=body).status_code == 422


def test_ingest_rejects_dangling_evidence(fresh_graph):
    bad = {"evidence": [{"id": "ev-20001", "source": "dns_snapshot", "relation": "hosted_on",
                         "subject": "domain:nowhere.example", "object": "ip:192.0.2.1",
                         "observed_at": "2026-12-01"}]}
    assert client.post("/api/ingest", json=bad).status_code == 422


def test_public_demo_mode_blocks_ingest(monkeypatch):
    import scamgraph.api as api
    monkeypatch.setattr(api, "READ_ONLY", True)
    assert client.post("/api/ingest", json={}).status_code == 403
    assert client.get("/api/health").json()["read_only"] is True


def test_ai_endpoint_is_rate_limited(monkeypatch):
    import scamgraph.api as api
    monkeypatch.setattr(api, "AI_LIMIT_PER_HOUR", 2)
    api._ai_calls.clear()
    seed = "earn-daily-india87.example"
    codes = [client.post("/api/investigate", json={"seed": seed}).status_code for _ in range(3)]
    api._ai_calls.clear()
    assert codes == [200, 200, 429]
