"""The common video table every data source is converted to.

Public data (YouTube Data API or any channel): views, likes, comments, duration,
publish time, title, description, tags, category.

Owner-only data (only from the channel's own YouTube Studio export): watch time,
average view duration, average percentage viewed, impressions, click-through
rate, subscribers gained. These columns are left empty for other sources and the
app never estimates them.
"""
from __future__ import annotations

import pandas as pd

PUBLIC = ["video_id", "title", "description", "published_at", "duration_s", "views", "likes", "comments",
          "category", "tags"]
OWNER_ONLY = ["watch_time_hours", "avg_view_duration_s", "avg_pct_viewed", "impressions", "ctr", "subscribers_gained"]
COLUMNS = PUBLIC + OWNER_ONLY + ["source"]


class DataError(ValueError):
    """Raised with a message that can be shown to the user."""


def empty() -> pd.DataFrame:
    return pd.DataFrame(columns=COLUMNS)


def normalize(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """Add missing columns, fix types and validate. Returns a new frame in COLUMNS order."""
    out = df.copy()
    for col in COLUMNS:
        if col not in out.columns:
            out[col] = None
    out["source"] = source
    out["video_id"] = out["video_id"].astype(str).str.strip()
    out["title"] = out["title"].fillna("").astype(str)
    out["description"] = out["description"].fillna("").astype(str)
    out["category"] = out["category"].fillna("Unknown").astype(str)
    out["tags"] = out["tags"].apply(_as_list)
    out["published_at"] = pd.to_datetime(out["published_at"], utc=True, errors="coerce", format="mixed")
    for col in ["duration_s", "views", "likes", "comments", *OWNER_ONLY]:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    bad = out["published_at"].isna() | out["views"].isna() | (out["video_id"] == "")
    if bad.all():
        raise DataError("No usable rows: every video needs an id, a publish date and a view count.")
    out = out[~bad]
    if (out["views"] < 0).any():
        raise DataError("Views cannot be negative.")
    out = out.drop_duplicates("video_id", keep="last")
    return out[COLUMNS].sort_values("published_at").reset_index(drop=True)


def _as_list(v) -> list[str]:
    if isinstance(v, list):
        return [str(x) for x in v]
    if v is None or (isinstance(v, float) and pd.isna(v)) or v == "":
        return []
    return [t.strip() for t in str(v).replace("|", ",").split(",") if t.strip()]


def has_owner_metrics(df: pd.DataFrame) -> bool:
    return any(df[c].notna().any() for c in OWNER_ONLY if c in df)
