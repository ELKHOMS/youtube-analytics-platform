"""Read video tables from files.

* YouTube Studio export: Analytics > Advanced mode > Content tab > Export (CSV),
  either the downloaded .zip or its "Table data.csv". This is the only source
  of owner-only metrics such as retention, impressions and click-through rate.
* A plain CSV/Excel in this project's own column names (see ``schema.COLUMNS``).
"""
from __future__ import annotations

import io
import re
import zipfile

import pandas as pd

from .schema import DataError, normalize

# Studio header (lower-cased, spaces collapsed) -> our column
STUDIO_MAP = {
    "content": "video_id",
    "video title": "title",
    "video publish time": "published_at",
    "duration": "duration_s",
    "views": "views",
    "likes": "likes",
    "comments added": "comments",
    "watch time (hours)": "watch_time_hours",
    "average view duration": "avg_view_duration_s",
    "average percentage viewed (%)": "avg_pct_viewed",
    "impressions": "impressions",
    "impressions click-through rate (%)": "ctr",
    "subscribers": "subscribers_gained",
    "subscribers gained": "subscribers_gained",
}


def _hms(v) -> float | None:
    """'0:03:21' or '3:21' -> seconds; numbers pass through."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    parts = s.split(":")
    if not all(p.isdigit() for p in parts):
        return None
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return float(total)


def is_studio_export(df: pd.DataFrame) -> bool:
    cols = {_key(c) for c in df.columns}
    return {"content", "video title", "video publish time"} <= cols


def _key(c) -> str:
    return re.sub(r"\s+", " ", str(c).strip().lower())


def from_studio(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns={c: STUDIO_MAP[_key(c)] for c in df.columns if _key(c) in STUDIO_MAP})
    df = df[df["video_id"].astype(str).str.lower() != "total"]  # Studio's first row is the channel total
    if "avg_view_duration_s" in df:
        df["avg_view_duration_s"] = df["avg_view_duration_s"].map(_hms)
    if "ctr" in df:
        df["ctr"] = pd.to_numeric(df["ctr"], errors="coerce") / 100  # Studio gives percent
    if "avg_pct_viewed" in df:
        df["avg_pct_viewed"] = pd.to_numeric(df["avg_pct_viewed"], errors="coerce") / 100
    return normalize(df, "studio_export")


def read_table(raw: bytes, filename: str) -> pd.DataFrame:
    """Bytes of an uploaded file -> common video table."""
    name = filename.lower()
    try:
        if name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                table = [n for n in z.namelist() if n.lower().endswith("table data.csv")]
                if not table:
                    raise DataError("The zip has no 'Table data.csv'. Export from Studio's Advanced mode, Content tab.")
                df = pd.read_csv(z.open(table[0]), encoding="utf-8-sig")
        elif name.endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(raw))
        elif name.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")
        else:
            raise DataError("Upload a .csv, .xlsx or Studio .zip export.")
    except (zipfile.BadZipFile, UnicodeDecodeError, pd.errors.ParserError, ValueError) as exc:
        if isinstance(exc, DataError):
            raise
        raise DataError(f"Could not read the file: {exc}") from exc
    if df.empty:
        raise DataError("The file has no rows.")
    if is_studio_export(df):
        return from_studio(df)
    missing = [c for c in ("video_id", "published_at", "views") if c not in df.columns]
    if missing:
        raise DataError("Unrecognised columns. Use a YouTube Studio export, or a file with at least "
                        f"video_id, published_at and views (missing: {', '.join(missing)}).")
    return normalize(df, "file")
