import numpy as np
import pandas as pd
import pytest

from ytanalytics import analysis as A
from ytanalytics.recommendations import recommendations
from ytanalytics.schema import normalize

AS_OF = pd.Timestamp("2025-06-01", tz="UTC")


def small():
    return A.enrich(normalize(pd.DataFrame({
        "video_id": ["a", "b", "c"], "title": ["5 SQL tips #sql", "Why SQL?", "Short one"],
        "description": ["", "#sql #data", "#shorts"],
        "published_at": ["2025-05-01T16:00:00Z", "2025-05-10T08:00:00Z", "2025-05-30T10:00:00Z"],
        "duration_s": [600, 900, 30], "views": [1000, 400, 50], "likes": [50, None, 1], "comments": [5, None, 0],
    }), "file"), AS_OF, tz="Africa/Cairo")


def test_enrich_basics():
    d = small()
    a = d.set_index("video_id")
    assert a.loc["a", "age_days"] == pytest.approx(30.333, abs=0.01)
    assert a.loc["a", "engagement_rate"] == pytest.approx(0.055)
    assert np.isnan(a.loc["b", "engagement_rate"])  # hidden likes and comments: unknown, not 0
    assert a.loc["c", "is_short"] and not a.loc["a", "is_short"]
    assert a.loc["a", "hour"] == 19  # 16:00 UTC is 19:00 in Cairo (summer time)
    assert a.loc["a", "title_has_number"] and a.loc["b", "title_is_question"]
    assert a.loc["b", "hashtags"] == ["data", "sql"]
    assert not a.loc["c", "mature"]  # 2 days old


def test_date_only_sources_have_no_hour(studio):
    assert studio["hour"].isna().all()
    assert studio["weekday"].notna().all()


def test_relative_performance_is_centred_and_age_adjusted(public):
    perf = public["performance"].dropna()
    assert perf.median() == pytest.approx(1.0, abs=0.15)
    # not just "older = better": correlation with age is ~0 after adjustment
    m = public.dropna(subset=["performance"])
    assert abs(np.corrcoef(np.log(m["age_days"]), np.log(m["performance"]))[0, 1]) < 0.05


def test_kpis(public):
    k = A.kpis(public)
    assert k["videos"] == len(public)
    assert k["total_views"] == public["views"].sum()
    assert k["engagement_rate"] == pytest.approx((public["likes"].sum() + public["comments"].sum()) / public["views"].sum())


def test_finds_planted_title_effects(public):
    t = A.title_analysis(public).set_index("feature")
    assert t.loc["Number in title", "significant"] and t.loc["Number in title", "ratio"] > 1.2
    assert t.loc["Question in title", "ratio"] < 0.9


def test_compare_groups_reports_counts_and_test(public):
    r = A.compare_groups(public, "category")
    assert r["significant"]  # the generator makes interview (People & Blogs) videos stronger
    best = r["table"].sort_values("median_performance").iloc[-1]
    assert best["category"] == "People & Blogs"
    assert r["table"]["videos"].sum() == public["performance"].notna().sum()


def test_binary_effect_needs_enough_videos(public):
    assert A.binary_effect(public.head(8), "title_has_number") is None


def test_keyword_terms_use_adjacent_words_only():
    assert "sql excel" not in A.terms("SQL vs Excel")  # words split by a stopword are not a phrase
    assert "excel learn" not in A.terms("Excel: which one should you learn?")
    assert "learn sql" in A.terms("Learn SQL in 7 minutes")


def test_keyword_and_hashtag_tables(public):
    kw = A.keyword_analysis(public)
    assert (kw["videos"] >= 5).all()
    assert "interview" in set(kw["keyword"])
    ht = A.hashtag_analysis(public).set_index("hashtag")
    assert ht.loc["#interview", "median_performance"] > ht.loc["#excel", "median_performance"]


def test_owner_metrics_only_for_studio(public, studio):
    assert A.owner_metrics(public) is None
    om = A.owner_metrics(studio)
    assert om["duration_vs_retention"]["rho"] < -0.5
    assert 0 < om["median_ctr"] < 0.2


def test_recommendations_are_evidence_based(public, studio):
    recs = recommendations(public)
    titles = " ".join(r["title"] for r in recs)
    assert "Number in title" in titles
    assert all(r["evidence"] for r in recs)
    # the generator did not make any weekday better, so no "best day" is claimed
    assert not any(r["title"].startswith("Best upload day") for r in recs)
    assert any(r["area"] == "Retention" for r in recommendations(studio))
    assert not any(r["area"] == "Retention" for r in recs)  # no owner metrics from public data


def test_few_videos_gets_a_clear_message():
    recs = recommendations(small())
    assert recs[0]["title"] == "Not enough videos yet"
