"""Exportable reports: an Excel workbook and a single-file HTML report."""
from __future__ import annotations

import html
import io
from datetime import datetime, timezone

import pandas as pd

from . import analysis as A
from . import charts as C
from .recommendations import recommendations

VIDEO_COLS = ["video_id", "title", "published_at", "format", "duration_s", "category", "views", "likes", "comments",
              "engagement_rate", "views_per_day", "performance"]


def _naive(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in out.columns:
        if isinstance(out[c].dtype, pd.DatetimeTZDtype):
            out[c] = out[c].dt.tz_convert(None)
    return out


def excel(d: pd.DataFrame, channel_title: str) -> bytes:
    buf = io.BytesIO()
    k = A.kpis(d)
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame([{"metric": key, "value": str(v)} for key, v in k.items()]).to_excel(xw, sheet_name="summary", index=False)
        _naive(d[[c for c in VIDEO_COLS if c in d]]).sort_values("views", ascending=False).to_excel(xw, sheet_name="videos", index=False)
        A.title_analysis(d).to_excel(xw, sheet_name="titles", index=False)
        A.compare_groups(d, "weekday")["table"].to_excel(xw, sheet_name="weekday", index=False)
        if d["hour"].notna().any():
            A.compare_groups(d, "hour")["table"].to_excel(xw, sheet_name="hour", index=False)
        A.compare_groups(d, "category")["table"].to_excel(xw, sheet_name="category", index=False)
        A.keyword_analysis(d).to_excel(xw, sheet_name="keywords", index=False)
        A.hashtag_analysis(d).to_excel(xw, sheet_name="hashtags", index=False)
        pd.DataFrame(recommendations(d)).to_excel(xw, sheet_name="recommendations", index=False)
        om = A.owner_metrics(d)
        if om:
            om["retention_by_duration"].to_excel(xw, sheet_name="retention", index=False)
    return buf.getvalue()


def html_report(d: pd.DataFrame, channel_title: str, source_note: str) -> str:
    k = A.kpis(d)
    recs = recommendations(d)
    figs = [C.views_by_video(d), C.group_bars(A.compare_groups(d, "weekday")["table"], "weekday", "Performance by upload day")]
    kw = A.keyword_analysis(d, min_videos=5)
    if not kw.empty:
        figs.append(C.ranked_bars(kw, "keyword", "Title words: median performance"))
    om = A.owner_metrics(d)
    if om:
        figs.append(C.retention_chart(om["retention_by_duration"]))
    charts = "".join(f.to_html(full_html=False, include_plotlyjs="cdn" if i == 0 else False) for i, f in enumerate(figs))
    rec_html = "".join(
        f"<li><b>[{r['priority']}] {html.escape(r['area'])}: {html.escape(r['title'])}</b><br>"
        f"{html.escape(r['evidence'])}<br><i>{html.escape(r['action'])}</i></li>" for r in recs)
    eng = f"{k['engagement_rate']:.2%}" if k.get("engagement_rate") is not None else "n/a"
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(channel_title)} report</title>
<style>body{{font-family:Inter,Arial,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#0f172a}}
.k{{display:flex;gap:1rem;flex-wrap:wrap}}.k div{{border:1px solid #e5e7eb;border-radius:10px;padding:.8rem 1rem}}
.k b{{display:block;font-size:1.4rem}}li{{margin:.6rem 0}}.note{{color:#64748b}}</style></head><body>
<h1>{html.escape(channel_title)}</h1>
<p class="note">{html.escape(source_note)} · generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC</p>
<div class="k"><div>Videos<b>{k['videos']:,}</b></div><div>Total views<b>{k['total_views']:,}</b></div>
<div>Median views<b>{k['median_views']:,.0f}</b></div><div>Engagement rate<b>{eng}</b></div>
<div>Uploads per week<b>{k['uploads_per_week']:.1f}</b></div></div>
<h2>Recommendations</h2><ul>{rec_html}</ul><h2>Charts</h2>{charts}
<p class="note">"Performance" is views divided by what is typical for a video of the same age and format on this channel.</p>
</body></html>"""
