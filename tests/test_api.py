import httpx
import pytest
from fastapi.testclient import TestClient

from ytanalytics import api
from ytanalytics.store import Store

from .conftest import ROOT
from .test_youtube_api import fake_youtube


@pytest.fixture
def client(tmp_path, monkeypatch):
    s = Store(f"sqlite:///{tmp_path / 'api.db'}")
    monkeypatch.setattr(api, "store", lambda: s)
    return TestClient(api.app)


def test_health(client, monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    assert client.get("/api/health").json() == {"status": "ok", "youtube_api_configured": False}


def test_analyze_upload(client):
    raw = (ROOT / "data" / "sample_studio_export.csv").read_bytes()
    r = client.post("/api/analyze", files={"file": ("Table data.csv", raw, "text/csv")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kpis"]["videos"] == 218
    assert body["hour"] is None  # Studio export has dates only
    assert body["owner_metrics"]["median_ctr"] > 0
    assert any(x["area"] == "Retention" for x in body["recommendations"])
    assert body["forecast_model"]["median_error"] < body["forecast_model"]["baseline_error"]


def test_analyze_rejects_bad_file(client):
    r = client.post("/api/analyze", files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")})
    assert r.status_code == 422 and "missing" in r.json()["detail"]


def test_channel_needs_key(client, monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    assert client.get("/api/channel", params={"ref": "@test"}).status_code == 503


def test_channel_with_fake_youtube(client, monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "test-key")
    real = api.YouTubeClient
    monkeypatch.setattr(api, "YouTubeClient",
                        lambda key: real(key, http=httpx.Client(transport=httpx.MockTransport(fake_youtube))))
    r = client.get("/api/channel", params={"ref": "https://www.youtube.com/@test"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["channel"]["title"] == "Test Channel" and body["kpis"]["videos"] == 3
    assert body["owner_metrics"] is None  # never claimed for public data
    assert [c["key"] for c in client.get("/api/channels").json()] == ["UC" + "a" * 22]
    assert client.get(f"/api/channels/UC{'a' * 22}/growth").status_code == 404  # one day of snapshots so far
    bad = client.get("/api/channel", params={"ref": "not a channel!!"})
    assert bad.status_code == 422
