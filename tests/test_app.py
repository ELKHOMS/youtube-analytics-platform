"""Run the real Streamlit app headlessly on both sample formats."""
import os

import pytest
from streamlit.testing.v1 import AppTest

from .conftest import ROOT


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("YTA_DATABASE_URL", f"sqlite:///{tmp_path / 'app.db'}")
    monkeypatch.chdir(tmp_path)


def run():
    return AppTest.from_file(os.fspath(ROOT / "app.py"), default_timeout=120).run()


def test_sample_public():
    at = run()
    assert not at.exception, at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Videos"] == "218"
    assert metrics["Days tracked"] == "30"  # growth from the sample snapshots
    assert "Expected vs typical" in metrics
    assert not any("Avg % viewed" in k for k in metrics)  # no owner metrics for public data


def test_sample_studio():
    at = run()
    at.sidebar.radio[1].set_value("YouTube Studio export").run()
    assert not at.exception, at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Avg % viewed (long)"].endswith("%")
    assert any("without times" in i.value for i in at.info)


def test_api_source_without_key_shows_empty_state(monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    at = run()
    at.sidebar.radio[0].set_value("YouTube Data API").run()
    assert not at.exception
    assert any("Choose a data source" in i.value for i in at.info)
