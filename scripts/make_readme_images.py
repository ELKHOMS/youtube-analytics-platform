"""Render the README charts from the SYNTHETIC sample channel with the app's own code.

Run:  python scripts/make_readme_images.py   (needs kaleido 0.2: pip install "kaleido==0.2.1")
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly
import plotly.graph_objects as go

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ytanalytics import analysis as A  # noqa: E402
from ytanalytics import charts as C  # noqa: E402
from ytanalytics.forecast import channel_projection  # noqa: E402
from ytanalytics.importers import read_table  # noqa: E402
from ytanalytics.store import growth  # noqa: E402

OUT = ROOT / "docs" / "images"
AS_OF = pd.Timestamp("2025-12-20 12:00", tz="UTC")


def save(fig: go.Figure, name: str, height: int = 440) -> None:
    from kaleido.scopes.plotly import PlotlyScope
    js = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"
    fig.update_layout(width=1000, height=height)
    png = PlotlyScope(plotlyjs=str(js)).transform(fig.to_plotly_json(), format="png", width=1000, height=height, scale=2)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_bytes(png)
    print("wrote", name)


def main() -> None:
    f = ROOT / "data" / "sample_studio_export.csv"
    studio = A.enrich(read_table(f.read_bytes(), f.name), AS_OF)
    f = ROOT / "data" / "sample_channel.csv"
    public = A.enrich(read_table(f.read_bytes(), f.name), AS_OF)

    save(C.views_by_video(public), "videos.png")
    t = A.title_analysis(public)
    t = t[t["with"].notna()]
    fig = go.Figure([go.Bar(name="With", x=t["feature"], y=t["with"], marker_color=C.RED,
                            text=[f"{v:.2f}×{' *' if s else ''}" for v, s in zip(t["with"], t["significant"])],
                            textposition="outside"),
                     go.Bar(name="Without", x=t["feature"], y=t["without"], marker_color=C.GREY,
                            text=[f"{v:.2f}×" for v in t["without"]], textposition="outside")])
    fig.add_hline(y=1, line_dash="dash")
    fig.update_layout(barmode="group", title="Title styles: median views vs expected (long videos; * = p < 0.05)")
    save(C._style(fig), "titles.png")
    save(C.ranked_bars(A.keyword_analysis(public), "keyword", "Title words and phrases (5+ videos)", n=12),
         "keywords.png", 520)
    save(C.group_bars(A.compare_groups(public, "weekday")["table"], "weekday",
                      "Upload day: no day is clearly better (p = 0.59)"), "weekday.png")
    save(C.retention_chart(A.owner_metrics(studio)["retention_by_duration"]), "retention.png", 380)
    snaps = pd.read_csv(ROOT / "data" / "sample_snapshots.csv").rename(columns={"fetched_at": "day"})
    snaps["day"] = pd.to_datetime(snaps["day"]).dt.date
    g = growth(snaps)
    save(C.growth_chart(g["daily"], channel_projection(g["daily"])), "growth.png")


if __name__ == "__main__":
    main()
