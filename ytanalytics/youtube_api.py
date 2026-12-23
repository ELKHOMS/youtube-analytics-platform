"""Client for the official YouTube Data API v3 (public data only).

Needs an API key from Google Cloud (YouTube Data API v3 enabled), given as
``YOUTUBE_API_KEY`` or typed in the app. The key is never stored on disk.

Quota: the default daily quota is 10,000 units. A channel analysis costs about
2 + ceil(videos / 50) * 2 units (channels.list, videoCategories.list, then
playlistItems.list and videos.list per 50 videos), so 500 videos cost about 22.

What the API does NOT give for someone else's channel (and this client never
invents): watch time, retention, impressions, click-through rate, traffic
sources, subscriber changes per video. Those come only from the owner's
YouTube Studio export.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import httpx
import pandas as pd

from .schema import DataError, normalize

BASE = "https://www.googleapis.com/youtube/v3"
_DURATION = re.compile(r"P(?:(?P<d>\d+)D)?(?:T(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?)?$")


def parse_duration(iso: str | None) -> float | None:
    """ISO-8601 duration (PT1H2M3S) -> seconds."""
    if not iso:
        return None
    m = _DURATION.match(iso)
    if not m:
        return None
    d, h, mi, s = (int(m.group(k) or 0) for k in "dhms")
    return float(((d * 24 + h) * 60 + mi) * 60 + s)


@dataclass
class ChannelRef:
    kind: str  # "id" | "handle" | "username"
    value: str


def parse_channel_ref(text: str) -> ChannelRef:
    """Accepts a channel URL, @handle or UC... id."""
    t = text.strip()
    if not t:
        raise DataError("Enter a channel URL, @handle or channel ID.")
    m = re.search(r"youtube\.com/(channel/(?P<id>UC[\w-]{22})|@(?P<h>[\w.\-]+)|user/(?P<u>[\w.\-]+)|c/(?P<c>[\w.\-]+))", t)
    if m:
        if m.group("id"):
            return ChannelRef("id", m.group("id"))
        if m.group("h"):
            return ChannelRef("handle", "@" + m.group("h"))
        if m.group("u"):
            return ChannelRef("username", m.group("u"))
        return ChannelRef("handle", "@" + m.group("c"))  # legacy /c/ names usually match the handle
    if re.fullmatch(r"UC[\w-]{22}", t):
        return ChannelRef("id", t)
    if re.fullmatch(r"@?[\w.\-]{3,100}", t):
        return ChannelRef("handle", t if t.startswith("@") else "@" + t)
    raise DataError("That doesn't look like a YouTube channel URL, @handle or channel ID.")


def estimated_quota(n_videos: int) -> int:
    pages = max(1, math.ceil(n_videos / 50))
    return 2 + 2 * pages


class YouTubeClient:
    def __init__(self, api_key: str, http: httpx.Client | None = None):
        if not api_key or not api_key.strip():
            raise DataError("A YouTube Data API key is required for this source.")
        self._key = api_key.strip()
        self._http = http or httpx.Client(timeout=20)

    def _get(self, endpoint: str, **params) -> dict:
        params["key"] = self._key
        try:
            r = self._http.get(f"{BASE}/{endpoint}", params=params)
        except httpx.HTTPError as exc:
            raise DataError(f"Could not reach the YouTube API: {exc.__class__.__name__}") from exc
        if r.status_code != 200:
            reason, message = "", r.text[:200]
            try:
                err = r.json()["error"]
                message = err.get("message", message)
                reason = (err.get("errors") or [{}])[0].get("reason", "")
            except (ValueError, KeyError):
                pass
            if reason in ("quotaExceeded", "dailyLimitExceeded"):
                raise DataError("The API key's daily quota is used up. It resets at midnight Pacific time.")
            if reason in ("keyInvalid", "badRequest") or "API key not valid" in message:
                raise DataError("The YouTube API key is not valid.")
            if r.status_code == 403:
                raise DataError(f"The YouTube API refused the request: {message}")
            raise DataError(f"YouTube API error {r.status_code}: {message}")
        return r.json()

    def channel(self, ref: ChannelRef) -> dict:
        param = {"id": "id", "handle": "forHandle", "username": "forUsername"}[ref.kind]
        data = self._get("channels", part="snippet,statistics,contentDetails", **{param: ref.value})
        items = data.get("items") or []
        if not items:
            raise DataError(f"No channel found for {ref.value}.")
        c = items[0]
        stats = c.get("statistics", {})
        return {
            "channel_id": c["id"],
            "title": c["snippet"]["title"],
            "description": c["snippet"].get("description", ""),
            "created_at": c["snippet"].get("publishedAt"),
            "country": c["snippet"].get("country"),
            "subscribers": None if stats.get("hiddenSubscriberCount") else _int(stats.get("subscriberCount")),
            "total_views": _int(stats.get("viewCount")),
            "video_count": _int(stats.get("videoCount")),
            "uploads_playlist": c["contentDetails"]["relatedPlaylists"]["uploads"],
        }

    def upload_ids(self, playlist_id: str, limit: int = 500) -> list[str]:
        ids, token = [], None
        while len(ids) < limit:
            params = {"part": "contentDetails", "playlistId": playlist_id, "maxResults": 50}
            if token:
                params["pageToken"] = token
            data = self._get("playlistItems", **params)
            ids += [i["contentDetails"]["videoId"] for i in data.get("items", [])]
            token = data.get("nextPageToken")
            if not token:
                break
        return ids[:limit]

    def videos(self, ids: list[str]) -> list[dict]:
        out = []
        for i in range(0, len(ids), 50):
            data = self._get("videos", part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50]))
            out += data.get("items", [])
        return out

    def categories(self, region: str = "US") -> dict[str, str]:
        try:
            data = self._get("videoCategories", part="snippet", regionCode=region)
        except DataError:
            return {}
        return {c["id"]: c["snippet"]["title"] for c in data.get("items", [])}

    def channel_videos(self, ref: ChannelRef, limit: int = 500) -> tuple[dict, pd.DataFrame]:
        ch = self.channel(ref)
        ids = self.upload_ids(ch["uploads_playlist"], limit)
        if not ids:
            raise DataError("This channel has no public videos.")
        items = self.videos(ids)
        cats = self.categories()
        return ch, videos_frame(items, cats)


def _int(v) -> int | None:
    return int(v) if v not in (None, "") else None


def videos_frame(items: list[dict], categories: dict[str, str] | None = None) -> pd.DataFrame:
    """API ``videos.list`` items -> common table. Hidden like counts stay empty (not zero)."""
    categories = categories or {}
    rows = []
    for v in items:
        sn, st, cd = v.get("snippet", {}), v.get("statistics", {}), v.get("contentDetails", {})
        rows.append({
            "video_id": v["id"], "title": sn.get("title", ""), "description": sn.get("description", ""),
            "published_at": sn.get("publishedAt"), "duration_s": parse_duration(cd.get("duration")),
            "views": _int(st.get("viewCount")), "likes": _int(st.get("likeCount")),
            "comments": _int(st.get("commentCount")),
            "category": categories.get(sn.get("categoryId", ""), sn.get("categoryId") or "Unknown"),
            "tags": sn.get("tags", []),
        })
    return normalize(pd.DataFrame(rows), "youtube_api")
