"""Channel analysis on the common video table.

Every number comes from the loaded data. Comparisons report the number of
videos behind them and a significance test, and recommendations are only made
when the difference is clear (see ``recommendations``).

Lifetime views favour older videos, and Shorts get more views than long
videos. Comparisons therefore use **relative performance**: a video's views
divided by what is typical for a video of its age and format on this channel
(a log-log fit of views on age, with a Shorts/long-form term). 1.0 is typical;
1.5 means 50% more views than expected. Only videos older than 7 days are used.

A single download of lifetime views cannot separate "the channel grew" from
"older videos had more time", so growth over time is measured from stored
snapshots instead (see ``growth``).
"""
from __future__ import annotations

import re
from collections import Counter

import numpy as np
import pandas as pd
from scipy import stats

SHORT_MAX_S = 180  # YouTube allows Shorts up to 3 minutes
MIN_AGE_DAYS = 7
MIN_GROUP = 5
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
STOPWORDS = set("""a an and are as at be but by for from how i in into is it its my of on or our that the this to vs
was we what when which who why will with you your every should can do does than all using use your still worth
one which""".split())
HASHTAG = re.compile(r"#(\w+)", re.UNICODE)
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def enrich(df: pd.DataFrame, as_of: pd.Timestamp | None = None, tz: str = "Africa/Cairo") -> pd.DataFrame:
    """Add derived columns: age, velocity, engagement, format, timing and title features."""
    if df.empty:
        return df.assign(age_days=[], views_per_day=[])
    d = df.copy()
    as_of = as_of or pd.Timestamp.now(tz="UTC")
    d["age_days"] = ((as_of - d["published_at"]).dt.total_seconds() / 86400).clip(lower=0.5)
    d["views_per_day"] = d["views"] / d["age_days"]
    v = d["views"].replace(0, np.nan)
    d["like_rate"] = d["likes"] / v
    d["comment_rate"] = d["comments"] / v
    d["engagement_rate"] = (d["likes"].fillna(0) + d["comments"].fillna(0)) / v
    d.loc[d["likes"].isna() & d["comments"].isna(), "engagement_rate"] = np.nan
    text = (d["title"] + " " + d["description"]).str.lower()
    d["is_short"] = (d["duration_s"] <= SHORT_MAX_S) | text.str.contains("#shorts", regex=False)
    d["format"] = np.where(d["is_short"], "Short", "Long-form")
    d["duration_bucket"] = pd.cut(d["duration_s"], [0, 60, 180, 480, 900, 1500, np.inf],
                                  labels=["< 1 min", "1-3 min", "3-8 min", "8-15 min", "15-25 min", "25+ min"])
    local = d["published_at"].dt.tz_convert(tz)
    d["weekday"] = pd.Categorical(local.dt.day_name(), categories=WEEKDAYS, ordered=True)
    # Studio exports give the date only; then the hour is unknown, not midnight.
    time_known = bool((d["published_at"].dt.strftime("%H:%M:%S") != "00:00:00").any())
    d["hour"] = local.dt.hour if time_known else np.nan
    d["publish_month"] = local.dt.tz_localize(None).dt.to_period("M").dt.to_timestamp()
    t = d["title"]
    d["title_length"] = t.str.len()
    d["title_has_number"] = t.str.contains(r"\d")
    d["title_is_question"] = t.str.contains(r"\?")
    d["title_has_brackets"] = t.str.contains(r"[\[\(]")
    d["title_has_emoji"] = t.str.contains(EMOJI)
    d["title_has_caps_word"] = t.str.contains(r"\b(?!(?:SQL|API|CSV|DAX|KPI|USA|PDF)\b)[A-Z]{3,}\b")
    d["hashtags"] = (d["title"] + " " + d["description"]).str.lower().map(lambda s: sorted(set(HASHTAG.findall(s))))
    d["mature"] = d["age_days"] >= MIN_AGE_DAYS
    d["performance"] = relative_performance(d)
    return d


def relative_performance(d: pd.DataFrame) -> pd.Series:
    """views / expected views for the video's age and format (NaN for videos younger than 7 days)."""
    m = d["mature"] & (d["views"] >= 0)
    out = pd.Series(np.nan, index=d.index)
    if m.sum() < 5:
        return out
    y = np.log1p(d.loc[m, "views"].astype(float))
    cols = [np.ones(m.sum()), np.log(d.loc[m, "age_days"].astype(float))]
    if d.loc[m, "is_short"].nunique() > 1:
        cols.append(d.loc[m, "is_short"].astype(float).values)
    X = np.column_stack(cols)
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    out[m] = np.exp(y - X @ coef)
    return out


def kpis(d: pd.DataFrame) -> dict:
    if d.empty:
        return {"videos": 0}
    m = d[d["mature"]]
    span_days = max((d["published_at"].max() - d["published_at"].min()).days, 1)
    return {
        "videos": int(len(d)),
        "total_views": int(d["views"].sum()),
        "median_views": float(d["views"].median()),
        "median_views_per_day": float(m["views_per_day"].median()) if len(m) else None,
        "total_likes": int(d["likes"].sum()) if d["likes"].notna().any() else None,
        "total_comments": int(d["comments"].sum()) if d["comments"].notna().any() else None,
        "engagement_rate": float((d["likes"].fillna(0).sum() + d["comments"].fillna(0).sum()) / d["views"].sum())
        if d["views"].sum() and (d["likes"].notna().any() or d["comments"].notna().any()) else None,
        "uploads_per_week": float(len(d) / span_days * 7),
        "shorts_share": float(d["is_short"].mean()),
        "first_upload": d["published_at"].min(),
        "last_upload": d["published_at"].max(),
        "top_video": d.loc[d["views"].idxmax(), "title"],
    }


def outliers(d: pd.DataFrame, high: float = 2.0, low: float = 0.5) -> pd.DataFrame:
    """Videos far above or below expectation for their age and format."""
    m = d.dropna(subset=["performance"])
    out = m[(m["performance"] >= high) | (m["performance"] <= low)].copy()
    out["label"] = np.where(out["performance"] >= high, "Over-performer", "Under-performer")
    return out.sort_values("performance", ascending=False)


def frequency(d: pd.DataFrame) -> dict:
    if len(d) < 2:
        return {"monthly": pd.DataFrame(), "median_gap_days": None, "longest_gap_days": None}
    gaps = d["published_at"].sort_values().diff().dt.total_seconds().dropna() / 86400
    monthly = d.groupby(["publish_month", "format"]).size().unstack(fill_value=0)
    return {"monthly": monthly, "median_gap_days": float(gaps.median()), "longest_gap_days": float(gaps.max()),
            "recent_90d_uploads": int((d["published_at"] >= d["published_at"].max() - pd.Timedelta(days=90)).sum())}


def compare_groups(d: pd.DataFrame, by: str, metric: str = "performance", min_n: int = MIN_GROUP) -> dict:
    """Median of ``metric`` per group with counts and a Kruskal-Wallis test across groups with >= min_n videos."""
    m = d[d["mature"]].dropna(subset=[metric])
    table = (m.groupby(by, observed=True)[metric].agg(["median", "mean", "count"]).reset_index()
             .rename(columns={"median": f"median_{metric}", "mean": f"mean_{metric}", "count": "videos"}))
    groups = [g[metric].values for _, g in m.groupby(by, observed=True) if len(g) >= min_n]
    p = float(stats.kruskal(*groups).pvalue) if len(groups) >= 2 else None
    table["enough_data"] = table["videos"] >= min_n
    return {"table": table, "p_value": p, "significant": p is not None and p < 0.05}


def binary_effect(d: pd.DataFrame, flag: str, metric: str = "performance", min_n: int = MIN_GROUP) -> dict | None:
    """Median metric with vs without a feature, ratio, and a Mann-Whitney U test."""
    m = d[d["mature"]].dropna(subset=[metric])
    yes, no = m[m[flag].astype(bool)][metric], m[~m[flag].astype(bool)][metric]
    if len(yes) < min_n or len(no) < min_n:
        return None
    p = float(stats.mannwhitneyu(yes, no).pvalue)
    return {"feature": flag, "with": float(yes.median()), "without": float(no.median()),
            "ratio": float(yes.median() / no.median()) if no.median() else None,
            "n_with": int(len(yes)), "n_without": int(len(no)), "p_value": p, "significant": p < 0.05}


TITLE_FEATURES = {"title_has_number": "Number in title", "title_is_question": "Question in title",
                  "title_has_brackets": "Brackets in title", "title_has_emoji": "Emoji in title",
                  "title_has_caps_word": "ALL-CAPS word in title"}


def title_analysis(d: pd.DataFrame, fmt: str | None = "Long-form") -> pd.DataFrame:
    """Title features vs velocity, within one format so Shorts don't skew long-form results."""
    x = d if fmt is None else d[d["format"] == fmt]
    rows = []
    for flag, label in TITLE_FEATURES.items():
        r = binary_effect(x, flag)
        if r:
            rows.append({"feature": label, **{k: v for k, v in r.items() if k != "feature"}})
    lengths = x[x["mature"]].dropna(subset=["performance"])
    if len(lengths) >= 10:
        rho, p = stats.spearmanr(lengths["title_length"], lengths["performance"])
        rows.append({"feature": "Title length (correlation)", "with": None, "without": None, "ratio": float(rho),
                     "n_with": int(len(lengths)), "n_without": None, "p_value": float(p), "significant": p < 0.05})
    return pd.DataFrame(rows)


def _words(title: str) -> list[str]:
    return [w.strip(".") for w in re.findall(r"#?[a-z][a-z0-9+.]*|[\u0600-\u06FF]+", title.lower())]


def _keep(w: str) -> bool:
    return len(w) > 2 and w not in STOPWORDS and not w.startswith("#")


def tokens(title: str) -> list[str]:
    return [w for w in _words(title) if _keep(w)]


def terms(title: str) -> set[str]:
    """Single words plus two-word phrases made of words that are next to each other in the title."""
    ws = _words(title)
    return {w for w in ws if _keep(w)} | {f"{a} {b}" for a, b in zip(ws, ws[1:]) if _keep(a) and _keep(b)}


def keyword_analysis(d: pd.DataFrame, min_videos: int = 5) -> pd.DataFrame:
    """Words (and two-word phrases) in titles: median velocity of videos using them vs the channel median."""
    m = d.dropna(subset=["performance"])
    if m.empty:
        return pd.DataFrame(columns=["keyword", "videos", "median_performance"])
    found: dict[str, list[int]] = {}
    for idx, title in m["title"].items():
        for t in terms(title):
            found.setdefault(t, []).append(idx)
    rows = [{"keyword": k, "videos": len(ix), "median_performance": float(m.loc[ix, "performance"].median())}
            for k, ix in found.items() if len(ix) >= min_videos and len(ix) < len(m)]
    out = pd.DataFrame(rows, columns=["keyword", "videos", "median_performance"])
    return out.sort_values(["median_performance", "videos"], ascending=[False, False]).reset_index(drop=True)


def hashtag_analysis(d: pd.DataFrame, min_videos: int = 3) -> pd.DataFrame:
    m = d.dropna(subset=["performance"])
    if m.empty:
        return pd.DataFrame(columns=["hashtag", "videos", "median_performance"])
    counts = Counter(h for hs in m["hashtags"] for h in hs)
    rows = []
    for h, n in counts.items():
        if n >= min_videos:
            mask = m["hashtags"].map(lambda hs, h=h: h in hs)
            rows.append({"hashtag": "#" + h, "videos": n, "median_performance": float(m[mask]["performance"].median())})
    out = pd.DataFrame(rows, columns=["hashtag", "videos", "median_performance"])
    return out.sort_values("videos", ascending=False).reset_index(drop=True)


def monthly_performance(d: pd.DataFrame) -> pd.DataFrame:
    """Per upload month: uploads and median velocity of those uploads (how new content performs over time)."""
    m = d[d["mature"]]
    if m.empty:
        return pd.DataFrame()
    g = m.groupby("publish_month")
    out = pd.DataFrame({"uploads": g.size(), "median_views_per_day": g["views_per_day"].median(),
                        "views": g["views"].sum()}).reset_index()
    return out


def owner_metrics(d: pd.DataFrame) -> dict | None:
    """Retention and click-through analysis. Only for data from the channel's own Studio export."""
    if not d["avg_pct_viewed"].notna().any():
        return None
    long = d[(d["format"] == "Long-form") & d["avg_pct_viewed"].notna()]
    out = {
        "avg_pct_viewed_long": float(long["avg_pct_viewed"].median()) if len(long) else None,
        "avg_pct_viewed_short": float(d[d["is_short"]]["avg_pct_viewed"].median()) if d["is_short"].any() else None,
        "median_ctr": float(d["ctr"].median()) if d["ctr"].notna().any() else None,
        "retention_by_duration": long.groupby("duration_bucket", observed=True)["avg_pct_viewed"]
        .agg(["median", "count"]).reset_index(),
    }
    if len(long) >= 10:
        rho, p = stats.spearmanr(long["duration_s"], long["avg_pct_viewed"])
        out["duration_vs_retention"] = {"rho": float(rho), "p_value": float(p)}
    if d["ctr"].notna().sum() >= 10:
        rho, p = stats.spearmanr(d["ctr"], d["views"], nan_policy="omit")
        out["ctr_vs_views"] = {"rho": float(rho), "p_value": float(p)}
    return out
