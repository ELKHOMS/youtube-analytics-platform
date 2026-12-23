"""The API client against a fake YouTube server (httpx.MockTransport).

The JSON bodies below are hand-written in the shape the YouTube Data API v3 documents."""
import httpx
import pytest

from ytanalytics.schema import DataError
from ytanalytics.youtube_api import YouTubeClient, estimated_quota, parse_channel_ref, parse_duration

CHANNEL = {"items": [{"id": "UC" + "a" * 22, "snippet": {"title": "Test Channel", "publishedAt": "2020-01-01T00:00:00Z"},
                      "statistics": {"viewCount": "1000", "subscriberCount": "50", "hiddenSubscriberCount": False,
                                     "videoCount": "3"},
                      "contentDetails": {"relatedPlaylists": {"uploads": "UU" + "a" * 22}}}]}


def video(i, likes=True):
    stats = {"viewCount": str(100 * i), "commentCount": str(i)}
    if likes:
        stats["likeCount"] = str(10 * i)
    return {"id": f"v{i}", "snippet": {"title": f"Video {i}", "description": "#sql tips", "categoryId": "27",
                                       "publishedAt": f"2025-0{i}-01T17:30:00Z", "tags": ["sql"]},
            "statistics": stats, "contentDetails": {"duration": "PT12M30S" if i != 3 else "PT45S"}}


def make_client(handler):
    return YouTubeClient("test-key", http=httpx.Client(transport=httpx.MockTransport(handler)))


def fake_youtube(request: httpx.Request) -> httpx.Response:
    path, q = request.url.path, request.url.params
    assert q["key"] == "test-key"
    if path.endswith("/channels"):
        assert q.get("forHandle") == "@test" or q.get("id")
        return httpx.Response(200, json=CHANNEL)
    if path.endswith("/playlistItems"):
        if q.get("pageToken") == "p2":
            return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": "v3"}}]})
        return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": "v1"}},
                                                   {"contentDetails": {"videoId": "v2"}}], "nextPageToken": "p2"})
    if path.endswith("/videos"):
        ids = q["id"].split(",")
        return httpx.Response(200, json={"items": [video(int(i[1:]), likes=i != "v2") for i in ids]})
    if path.endswith("/videoCategories"):
        return httpx.Response(200, json={"items": [{"id": "27", "snippet": {"title": "Education"}}]})
    return httpx.Response(404)


def test_parse_duration():
    assert parse_duration("PT12M30S") == 750
    assert parse_duration("PT1H") == 3600
    assert parse_duration("P1DT2H") == 93600
    assert parse_duration("PT45S") == 45
    assert parse_duration(None) is None and parse_duration("garbage") is None


@pytest.mark.parametrize("text,kind,value", [
    ("https://www.youtube.com/@MyChannel", "handle", "@MyChannel"),
    ("https://youtube.com/@my.channel/videos", "handle", "@my.channel"),
    ("@MyChannel", "handle", "@MyChannel"),
    ("MyChannel", "handle", "@MyChannel"),
    ("https://www.youtube.com/channel/UC" + "x" * 22, "id", "UC" + "x" * 22),
    ("UC" + "x" * 22, "id", "UC" + "x" * 22),
    ("https://www.youtube.com/user/oldname", "username", "oldname"),
])
def test_parse_channel_ref(text, kind, value):
    ref = parse_channel_ref(text)
    assert (ref.kind, ref.value) == (kind, value)


def test_parse_channel_ref_rejects_junk():
    with pytest.raises(DataError):
        parse_channel_ref("")
    with pytest.raises(DataError):
        parse_channel_ref("not a channel!!")


def test_channel_videos_end_to_end():
    ch, df = make_client(fake_youtube).channel_videos(parse_channel_ref("@test"))
    assert ch["title"] == "Test Channel" and ch["subscribers"] == 50 and ch["video_count"] == 3
    assert list(df["video_id"]) == ["v1", "v2", "v3"]  # pagination followed, sorted by date
    assert list(df["duration_s"]) == [750, 750, 45]
    assert df.loc[df["video_id"] == "v2", "likes"].isna().all()  # hidden likes stay empty, not 0
    assert (df["category"] == "Education").all()
    assert df["published_at"].dt.tz is not None
    assert df["watch_time_hours"].isna().all()  # owner-only metrics are never filled from the public API


def test_quota_and_key_errors():
    def quota(_):
        return httpx.Response(403, json={"error": {"message": "quota", "errors": [{"reason": "quotaExceeded"}]}})

    def bad_key(_):
        return httpx.Response(400, json={"error": {"message": "API key not valid. Please pass a valid API key.",
                                                   "errors": [{"reason": "badRequest"}]}})
    with pytest.raises(DataError, match="quota"):
        make_client(quota).channel(parse_channel_ref("@xyz"))
    with pytest.raises(DataError, match="not valid"):
        make_client(bad_key).channel(parse_channel_ref("@xyz"))
    with pytest.raises(DataError, match="No channel"):
        make_client(lambda r: httpx.Response(200, json={"items": []})).channel(parse_channel_ref("@xyz"))
    with pytest.raises(DataError, match="key is required"):
        YouTubeClient("  ")


def test_quota_estimate():
    assert estimated_quota(50) == 4
    assert estimated_quota(500) == 22
