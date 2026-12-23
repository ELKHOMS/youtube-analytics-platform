"""Recommendations built from this channel's own numbers.

A rule only produces a recommendation when the data supports it: enough videos
on both sides and a significance test below 5%. Weaker signals are returned as
"worth testing" ideas, clearly labelled, and missing evidence is said out loud
(for example "no clear best upload day").
"""
from __future__ import annotations

import pandas as pd
from scipy import stats

from . import analysis as A


def _pct(x: float) -> str:
    return f"{abs(x - 1):.0%}"


def recommendations(d: pd.DataFrame) -> list[dict]:
    out: list[dict] = []
    m = d.dropna(subset=["performance"])
    if len(m) < 10:
        return [{"priority": "info", "area": "Data", "title": "Not enough videos yet",
                 "evidence": f"{len(m)} videos are older than 7 days; at least 10 are needed for comparisons.",
                 "action": "Keep publishing; the analysis fills in as the channel grows."}]

    # titles (long-form only, so Shorts don't skew it)
    t = A.title_analysis(d)
    for _, r in t.iterrows():
        if not r["significant"] or r["with"] is None or pd.isna(r["with"]):
            continue
        better = r["ratio"] > 1
        out.append({
            "priority": "high", "area": "Titles",
            "title": f"{r['feature']}: {'+' if better else '−'}{_pct(r['ratio'])} views",
            "evidence": f"Long videos with this got a median {r['with']:.2f}× typical views ({int(r['n_with'])} videos) "
                        f"vs {r['without']:.2f}× without ({int(r['n_without'])} videos), p = {r['p_value']:.3f}.",
            "action": ("Use it in more titles where it fits the video." if better
                       else "Avoid it, or test it against a direct title on your next uploads.")})

    # categories / topics
    cat = A.compare_groups(d, "category")
    if cat["significant"]:
        tb = cat["table"][cat["table"]["enough_data"]].sort_values("median_performance", ascending=False)
        best, worst = tb.iloc[0], tb.iloc[-1]
        out.append({"priority": "high", "area": "Content",
                    "title": f"'{best['category']}' videos do best",
                    "evidence": f"Median {best['median_performance']:.2f}× typical views over {int(best['videos'])} videos, "
                                f"vs {worst['median_performance']:.2f}× for '{worst['category']}' "
                                f"(Kruskal-Wallis p = {cat['p_value']:.3f}).",
                    "action": f"Plan more '{best['category']}' topics and check why '{worst['category']}' videos lag."})

    kw = A.keyword_analysis(d, min_videos=8)
    if not kw.empty:
        top = kw[kw["median_performance"] >= 1.3].head(3)
        if not top.empty:
            words = ", ".join(f"'{k}' ({v:.1f}×, {n} videos)" for k, v, n in
                              top[["keyword", "median_performance", "videos"]].itertuples(index=False))
            out.append({"priority": "medium", "area": "Content", "title": "Title words linked to stronger videos",
                        "evidence": f"Videos with these words in the title: {words}.",
                        "action": "Worth testing in new titles. This shows association, not proof that the word causes it."})

    # timing
    for by, label in (("weekday", "day"), ("hour", "hour")):
        if by == "hour" and d["hour"].isna().all():
            continue
        r = A.compare_groups(d, by)
        tb = r["table"][r["table"]["enough_data"]]
        if r["significant"] and len(tb):
            best = tb.sort_values("median_performance", ascending=False).iloc[0]
            when = best[by] if by == "weekday" else f"{int(best[by]):02d}:00"
            out.append({"priority": "medium", "area": "Timing", "title": f"Best upload {label}: {when}",
                        "evidence": f"Median {best['median_performance']:.2f}× typical over {int(best['videos'])} videos "
                                    f"(p = {r['p_value']:.3f}).",
                        "action": f"Schedule uploads for this {label} when possible."})
        elif r["p_value"] is not None:
            out.append({"priority": "info", "area": "Timing", "title": f"No clear best upload {label}",
                        "evidence": f"Differences between {label}s are within normal variation (p = {r['p_value']:.2f}).",
                        "action": "Pick a schedule you can keep; consistency matters more than the exact time."})

    # formats
    shorts, longs = d[d["is_short"]].dropna(subset=["like_rate"]), d[~d["is_short"]].dropna(subset=["like_rate"])
    if len(shorts) >= 5 and len(longs) >= 5:
        p = stats.mannwhitneyu(shorts["like_rate"], longs["like_rate"]).pvalue
        if p < 0.05:
            out.append({"priority": "medium", "area": "Formats", "title": "Shorts bring views; long videos bring engagement",
                        "evidence": f"Median like rate {shorts['like_rate'].median():.1%} on Shorts vs "
                                    f"{longs['like_rate'].median():.1%} on long videos (p = {p:.3g}); median views "
                                    f"{shorts['views'].median():,.0f} vs {longs['views'].median():,.0f}.",
                        "action": "Use Shorts to reach new viewers and point them to a related long video."})

    # repeat what worked
    over = A.outliers(d)
    over = over[over["label"] == "Over-performer"].head(3)
    if not over.empty:
        names = "; ".join(f"'{t}' ({p:.1f}×)" for t, p in over[["title", "performance"]].itertuples(index=False))
        out.append({"priority": "medium", "area": "Content", "title": "Make follow-ups to your over-performers",
                    "evidence": f"These did at least twice as well as expected for their age and format: {names}.",
                    "action": "Make a part 2, a deeper version or a Short that links to them."})

    # consistency
    f = A.frequency(d)
    if f["longest_gap_days"] and f["longest_gap_days"] > 30:
        out.append({"priority": "info", "area": "Consistency", "title": "Long gaps between uploads",
                    "evidence": f"Longest gap {f['longest_gap_days']:.0f} days; usual gap {f['median_gap_days']:.0f} days.",
                    "action": "Keep a small backlog of ready videos to cover busy weeks."})

    # owner-only metrics (Studio export)
    om = A.owner_metrics(d)
    if om:
        dr = om.get("duration_vs_retention")
        if dr and dr["p_value"] < 0.05 and dr["rho"] < -0.3:
            rb = om["retention_by_duration"]
            out.append({"priority": "high", "area": "Retention", "title": "Viewers watch a smaller share of longer videos",
                        "evidence": "Average percentage viewed by length: " + ", ".join(
                            f"{b} {v:.0%}" for b, v in rb[["duration_bucket", "median"]].itertuples(index=False))
                        + f" (Spearman ρ = {dr['rho']:.2f}).",
                        "action": "Tighten intros and cut slow parts; split very long tutorials into a series."})
        if om.get("median_ctr") is not None and om["median_ctr"] < 0.04:
            out.append({"priority": "high", "area": "Thumbnails", "title": "Low click-through rate",
                        "evidence": f"Median impressions click-through rate is {om['median_ctr']:.1%}.",
                        "action": "Test clearer thumbnails with fewer words and a single focal point."})
    order = {"high": 0, "medium": 1, "info": 2}
    return sorted(out, key=lambda r: order[r["priority"]])
