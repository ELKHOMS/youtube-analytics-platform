"""REST API (FastAPI) over the same analysis.

Run:  uvicorn ytanalytics.api:app --reload
Docs: http://localhost:8000/docs
"""
from __future__ import annotations

import math
import os
from datetime import date, datetime
from functools import lru_cache

import numpy as np
import pandas as pd
from fastapi import FastAPI, File, HTTPException, Query, UploadFile

from . import analysis as A
from .forecast import VideoModel, channel_projection
from .importers import read_table
from .recommendations import recommendations
from .schema import DataError
from .store import Store, growth
from .youtube_api import YouTubeClient, parse_channel_ref

app = FastAPI(title="YouTube Analytics API", version="1.0.0",
              description="Channel analytics from the YouTube Data API (public data) or YouTube Studio exports.")
MAX_UPLOAD = 50 * 1024 * 1024


@lru_cache
def store() -> Store:
    return Store()


def _clean(v):
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, pd.DataFrame):
        return _clean(v.to_dict(orient="records"))
    if isinstance(v, (pd.Timestamp, datetime, date)):
        return v.isoformat()
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        return None if math.isnan(v) or math.isinf(v) else round(float(v), 6)
    if isinstance(v, np.bool_):
        return bool(v)
    if v is pd.NaT or (v is not None and not isinstance(v, (str, bool, int)) and pd.isna(v)):
        return None
    return v


def summary(videos: pd.DataFrame, tz: str) -> dict:
    d = A.enrich(videos, tz=tz)
    out = {
        "kpis": A.kpis(d),
        "recommendations": recommendations(d),
        "titles": A.title_analysis(d),
        "weekday": A.compare_groups(d, "weekday"),
        "hour": A.compare_groups(d, "hour") if d["hour"].notna().any() else None,
        "categories": A.compare_groups(d, "category"),
        "keywords": A.keyword_analysis(d).head(30),
        "hashtags": A.hashtag_analysis(d),
        "outliers": A.outliers(d)[["video_id", "title", "views", "performance", "label"]],
        "owner_metrics": A.owner_metrics(d),
    }
    model = VideoModel.fit(d)
    if model:
        out["forecast_model"] = {"videos": model.n, "median_error": model.mdape, "baseline_error": model.baseline_mdape,
                                 "effects": model.effects()}
    return _clean(out)


@app.get("/api/health")
def health():
    return {"status": "ok", "youtube_api_configured": bool(os.environ.get("YOUTUBE_API_KEY"))}


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...), tz: str = Query("Africa/Cairo")):
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "File is larger than 50 MB")
    try:
        videos = read_table(raw, file.filename or "upload.csv")
    except DataError as exc:
        raise HTTPException(422, str(exc)) from exc
    return summary(videos, tz)


@app.get("/api/channel")
def channel(ref: str = Query(..., description="Channel URL, @handle or UC… id"),
            limit: int = Query(300, ge=1, le=1000), tz: str = Query("Africa/Cairo"), save: bool = True):
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        raise HTTPException(503, "YOUTUBE_API_KEY is not configured on the server.")
    try:
        ch, videos = YouTubeClient(key).channel_videos(parse_channel_ref(ref), limit)
    except DataError as exc:
        raise HTTPException(422, str(exc)) from exc
    if save:
        store().save(ch["channel_id"], ch["title"], videos)
    return {"channel": _clean({k: v for k, v in ch.items() if k != "uploads_playlist"}), **summary(videos, tz)}


@app.get("/api/channels")
def channels():
    return _clean(store().channels())


@app.get("/api/channels/{key}/growth")
def channel_growth(key: str):
    g = growth(store().snapshots(key))
    if g["days"] < 2:
        raise HTTPException(404, "Need snapshots from at least two different days for this channel.")
    proj = channel_projection(g["daily"])
    return _clean({"days": g["days"], "daily": g["daily"], "top_recent": g["top_recent"],
                   "projection": None if proj is None else {k: v for k, v in proj.items()}})
