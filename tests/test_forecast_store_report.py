import io
from datetime import date

import pandas as pd
import pytest
from openpyxl import load_workbook

from ytanalytics import report
from ytanalytics.forecast import VideoModel, channel_projection
from ytanalytics.store import growth

from .conftest import ROOT


def test_video_model(public):
    m = VideoModel.fit(public)
    assert m.n == public["performance"].notna().sum()
    assert m.mdape < m.baseline_mdape  # better than always guessing "typical"
    good = m.predict("5 SQL tricks every analyst should know", False, "Education")
    weak = m.predict("Is SQL worth learning?", False, "Education")
    assert good["multiplier"] > weak["multiplier"]
    assert good["low"] < good["multiplier"] < good["high"]
    assert good["expected_views"] == pytest.approx(good["reference_views"] * good["multiplier"], rel=1e-3, abs=1)
    assert VideoModel.fit(public.head(10)) is None


def test_store_and_growth(tmp_store, public_raw):
    snaps = pd.read_csv(ROOT / "data" / "sample_snapshots.csv")
    tmp_store.import_snapshots("sample", "Sample", snaps)
    g = growth(tmp_store.snapshots("sample"))
    assert g["days"] == 30
    last_day = snaps[snaps["fetched_at"] == snaps["fetched_at"].max()]["views"].sum()
    assert g["daily"]["total_views"].iloc[-1] == last_day
    assert (g["daily"]["views_gained"].dropna() >= 0).all()
    proj = channel_projection(g["daily"])
    assert proj["total_low"] <= proj["total"] <= proj["total_high"]
    assert proj["level"] == pytest.approx(g["daily"]["views_gained"].tail(14).mean())
    assert proj["total"] == pytest.approx(proj["level"] * 30)
    assert channel_projection(g["daily"].head(10)) is None  # needs 14+ days

    # saving the same day twice replaces that day's snapshot instead of doubling it
    tmp_store.save("chan", "Chan", public_raw.head(5), day=date(2025, 1, 1))
    tmp_store.save("chan", "Chan", public_raw.head(5), day=date(2025, 1, 1))
    assert len(tmp_store.snapshots("chan")) == 5
    assert set(tmp_store.channels()["key"]) == {"sample", "chan"}


def test_growth_carries_missing_days_forward():
    snaps = pd.DataFrame({"day": [date(2025, 1, 1), date(2025, 1, 1), date(2025, 1, 3)],
                          "video_id": ["a", "b", "a"], "views": [100, 50, 130]})
    g = growth(snaps)
    assert list(g["daily"]["total_views"]) == [150, 150, 180]  # 'b' not fetched on day 3 keeps 50
    assert growth(snaps.head(2))["days"] == 1


def test_reports(studio):
    wb = load_workbook(io.BytesIO(report.excel(studio, "Sample")), read_only=True)
    assert {"summary", "videos", "titles", "keywords", "recommendations", "retention"} <= set(wb.sheetnames)
    html = report.html_report(studio, "Sample <Channel>", "synthetic sample")
    assert "Sample &lt;Channel&gt;" in html and "Recommendations" in html and "plotly" in html
