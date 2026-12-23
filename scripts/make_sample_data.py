"""Generate the SYNTHETIC sample channel used by the demo and the tests.

"Sample Data Academy" does not exist. Its numbers are generated with a fixed
seed and a few patterns built in on purpose, so the analysis has something to
find: titles with numbers do better, interview and SQL topics do better,
evening uploads do slightly better, Shorts get views but few likes and
comments, and the audience grows over time.

Outputs (in data/):
  sample_channel.csv         public-style table (what the YouTube API returns)
  sample_studio_export.csv   the same videos in YouTube Studio export format,
                             with owner-only metrics (retention, CTR, ...)
  sample_snapshots.csv       30 daily view-count snapshots for growth tracking
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "data"
AS_OF = pd.Timestamp("2025-12-20 12:00", tz="UTC")
rng = np.random.default_rng(42)

TOPICS = {  # topic: (weight, view multiplier, hashtags)
    "SQL": (0.22, 1.30, ["#sql", "#dataanalysis"]),
    "Python": (0.20, 1.05, ["#python", "#pandas"]),
    "Power BI": (0.18, 0.95, ["#powerbi", "#dashboard"]),
    "Excel": (0.15, 0.85, ["#excel"]),
    "Interview": (0.10, 1.60, ["#datajobs", "#interview"]),
    "Statistics": (0.15, 0.70, ["#statistics"]),
}
TEMPLATES_NUM = ["{n} {t} tricks every analyst should know", "{n} {t} mistakes beginners make", "Learn {t} in {n} minutes",
                 "{n} {t} projects for your portfolio"]
TEMPLATES_PLAIN = ["{t} tutorial for beginners", "Complete {t} course", "How I use {t} at work", "{t} explained simply",
                   "Is {t} still worth learning?", "{t} vs Excel: which one should you learn?", "Build a {t} report step by step"]
CATEGORY = {"SQL": "Education", "Python": "Education", "Power BI": "Science & Technology", "Excel": "Education",
            "Interview": "People & Blogs", "Statistics": "Education"}


def make_videos() -> pd.DataFrame:
    start, end = pd.Timestamp("2023-01-03", tz="UTC"), AS_OF - pd.Timedelta(days=2)
    rows, t, i = [], start, 0
    while t < end:
        i += 1
        topic = rng.choice(list(TOPICS), p=[v[0] for v in TOPICS.values()])
        _, topic_mult, tags = TOPICS[topic]
        is_short = t >= pd.Timestamp("2024-03-01", tz="UTC") and rng.random() < 0.35
        with_number = rng.random() < 0.4
        title = (rng.choice(TEMPLATES_NUM).format(n=int(rng.choice([3, 5, 7, 10])), t=topic) if with_number
                 else rng.choice(TEMPLATES_PLAIN).format(t=topic))
        if is_short:
            title = title.split(":")[0][:60] + " #shorts"
        if rng.random() < 0.15:
            title += " [2025]" if t.year == 2025 else f" [{t.year}]"
        hour = int(rng.choice([9, 12, 15, 17, 18, 19, 20, 21], p=[.08, .12, .15, .15, .15, .15, .12, .08]))
        local = (t.normalize() + pd.Timedelta(hours=hour - 2))  # Cairo is UTC+2
        published = local + pd.Timedelta(minutes=int(rng.integers(0, 60)))
        duration = float(rng.integers(20, 59)) if is_short else float(rng.integers(6 * 60, 32 * 60))

        progress = (published - start) / (end - start)
        audience = 900 * (1 + 4.0 * progress)  # channel grows
        mult = topic_mult * (1.5 if with_number else 1.0) * (0.8 if "?" in title else 1.0)
        mult *= 1.3 if 17 <= hour <= 20 else 1.0
        mult *= 1.12 if published.dayofweek in (1, 3) else 1.0  # Tue, Thu (UTC; same day in Cairo for these hours)
        mult *= 2.4 if is_short else 1.0
        age = (AS_OF - published).days
        saturation = 1 - np.exp(-age / (6 if is_short else 25))
        views = audience * mult * saturation * rng.lognormal(0, 0.4)
        if rng.random() < 0.03:  # occasional viral hit
            views *= rng.uniform(6, 15)
        views = int(views)
        like_rate = rng.normal(0.016 if is_short else 0.045, 0.006)
        comment_rate = rng.normal(0.0008 if is_short else 0.004, 0.0012)
        tag_text = " ".join(tags)
        description = (f"In this video: {topic}. Free resources in the pinned comment.\n\n{tag_text}" if not is_short
                       else f"{topic} in under a minute {tag_text}")
        rows.append({
            "video_id": f"vid{i:04d}", "title": title, "description": description,
            "published_at": published.isoformat(), "duration_s": duration, "views": views,
            "likes": max(0, int(views * max(like_rate, 0.002))),
            "comments": max(0, int(views * max(comment_rate, 0.0))),
            "category": CATEGORY[topic], "tags": f"{topic.lower()},data analysis,tutorial",
            "_short": is_short,
        })
        t += pd.Timedelta(days=int(rng.choice([2, 3, 3, 4, 5, 7, 10])))
    return pd.DataFrame(rows)


def studio_export(v: pd.DataFrame) -> pd.DataFrame:
    """Same videos in Studio's 'Table data.csv' layout (owner-only metrics added)."""
    pct = np.where(v["_short"], rng.uniform(0.75, 1.15, len(v)),
                   np.clip(0.55 - v["duration_s"] / 3600 * 0.6 + rng.normal(0, 0.05, len(v)), 0.15, 0.7))
    ctr = np.clip(rng.normal(0.055, 0.015, len(v)) * np.where(v["title"].str.contains(r"\d"), 1.2, 1.0), 0.01, 0.15)
    avg_view = pct * v["duration_s"]
    rows = pd.DataFrame({
        "Content": v["video_id"], "Video title": v["title"],
        "Video publish time": pd.to_datetime(v["published_at"]).dt.strftime("%b %-d, %Y"),
        "Duration": v["duration_s"].astype(int), "Views": v["views"],
        "Watch time (hours)": (v["views"] * avg_view / 3600).round(4),
        "Subscribers": (v["views"] * rng.uniform(0.002, 0.012, len(v))).astype(int),
        "Average view duration": [f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{int(s % 60):02d}" for s in avg_view],
        "Average percentage viewed (%)": (pct * 100).round(2),
        "Impressions": (v["views"] / ctr).astype(int),
        "Impressions click-through rate (%)": (ctr * 100).round(2),
        "Likes": v["likes"], "Comments added": v["comments"],
    })
    total = {c: "" for c in rows.columns}
    total.update({"Content": "Total", "Views": int(rows["Views"].sum()),
                  "Watch time (hours)": round(float(rows["Watch time (hours)"].sum()), 4)})
    return pd.concat([pd.DataFrame([total]), rows], ignore_index=True)


def snapshots(v: pd.DataFrame) -> pd.DataFrame:
    """Daily lifetime views for the last 30 days, following each video's own growth curve."""
    out = []
    pub = pd.to_datetime(v["published_at"])
    for d in range(29, -1, -1):
        day = AS_OF - pd.Timedelta(days=d)
        for (_, r), p in zip(v.iterrows(), pub, strict=True):
            if p > day:
                continue
            k = 6 if r["_short"] else 25
            age_now, age_then = (AS_OF - p).days, (day - p).days
            frac = (1 - np.exp(-age_then / k)) / (1 - np.exp(-max(age_now, 1) / k))
            out.append({"fetched_at": day.date().isoformat(), "video_id": r["video_id"], "views": int(r["views"] * frac)})
    return pd.DataFrame(out)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    v = make_videos()
    v.drop(columns="_short").to_csv(OUT / "sample_channel.csv", index=False)
    studio_export(v).to_csv(OUT / "sample_studio_export.csv", index=False)
    snapshots(v).to_csv(OUT / "sample_snapshots.csv", index=False)
    print(f"{len(v)} videos, {int(v['_short'].sum())} Shorts, {v['views'].sum():,} views -> {OUT}")


if __name__ == "__main__":
    main()
