"""Snapshot storage: every refresh saves each video's view count for that day,
so growth (views gained per day/week) is measured, not guessed.

SQLite by default (``YTA_DATABASE_URL`` to use PostgreSQL)."""
from __future__ import annotations

import os
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import (
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
    delete,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class Channel(Base):
    __tablename__ = "channels"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(120), unique=True)  # channel id, or a name for file uploads
    title: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(30))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class Video(Base):
    __tablename__ = "videos"
    __table_args__ = (UniqueConstraint("channel_id", "video_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    video_id: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    published_at: Mapped[datetime] = mapped_column(DateTime)
    duration_s: Mapped[float | None] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(80), default="Unknown")


class Snapshot(Base):
    __tablename__ = "snapshots"
    __table_args__ = (UniqueConstraint("channel_id", "video_id", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    video_id: Mapped[str] = mapped_column(String(40))
    day: Mapped[date] = mapped_column(Date, index=True)
    views: Mapped[int] = mapped_column(Integer)
    likes: Mapped[int | None] = mapped_column(Integer)
    comments: Mapped[int | None] = mapped_column(Integer)


class Store:
    def __init__(self, url: str | None = None):
        url = url or os.environ.get("YTA_DATABASE_URL") or "sqlite:///yta.db"
        self.engine = create_engine(url)
        Base.metadata.create_all(self.engine)

    def _channel(self, s: Session, key: str, title: str, source: str) -> Channel:
        ch = s.scalar(select(Channel).where(Channel.key == key))
        if ch is None:
            ch = Channel(key=key, title=title, source=source)
            s.add(ch); s.flush()
        ch.title, ch.updated_at = title, datetime.now(timezone.utc)
        return ch

    def save(self, key: str, title: str, videos: pd.DataFrame, day: date | None = None) -> int:
        """Upsert videos and today's (or ``day``'s) snapshot. Returns the number of snapshot rows written."""
        day = day or datetime.now(timezone.utc).date()
        with Session(self.engine) as s:
            ch = self._channel(s, key, title, str(videos["source"].iloc[0]) if len(videos) else "file")
            known = {v.video_id: v for v in s.scalars(select(Video).where(Video.channel_id == ch.id))}
            for r in videos.itertuples():
                v = known.get(r.video_id) or Video(channel_id=ch.id, video_id=r.video_id)
                v.title, v.published_at = r.title[:300], r.published_at.to_pydatetime().replace(tzinfo=None)
                v.duration_s = None if pd.isna(r.duration_s) else float(r.duration_s)
                v.category = r.category
                s.add(v)
            s.execute(delete(Snapshot).where(Snapshot.channel_id == ch.id, Snapshot.day == day))
            s.add_all([Snapshot(channel_id=ch.id, video_id=r.video_id, day=day, views=int(r.views),
                                likes=None if pd.isna(r.likes) else int(r.likes),
                                comments=None if pd.isna(r.comments) else int(r.comments))
                       for r in videos.itertuples()])
            s.commit()
        return len(videos)

    def import_snapshots(self, key: str, title: str, snaps: pd.DataFrame) -> int:
        """Load historical snapshots (columns: fetched_at, video_id, views)."""
        with Session(self.engine) as s:
            ch = self._channel(s, key, title, "file")
            snaps = snaps.assign(day=pd.to_datetime(snaps["fetched_at"]).dt.date)
            s.execute(delete(Snapshot).where(Snapshot.channel_id == ch.id, Snapshot.day.in_(set(snaps["day"]))))
            s.add_all([Snapshot(channel_id=ch.id, video_id=str(r.video_id), day=r.day, views=int(r.views))
                       for r in snaps.itertuples()])
            s.commit()
        return len(snaps)

    def channels(self) -> pd.DataFrame:
        with Session(self.engine) as s:
            rows = s.execute(select(Channel.key, Channel.title, Channel.source, Channel.updated_at)).all()
        return pd.DataFrame(rows, columns=["key", "title", "source", "updated_at"])

    def snapshots(self, key: str) -> pd.DataFrame:
        with Session(self.engine) as s:
            ch = s.scalar(select(Channel).where(Channel.key == key))
            if ch is None:
                return pd.DataFrame(columns=["day", "video_id", "views"])
            rows = s.execute(select(Snapshot.day, Snapshot.video_id, Snapshot.views)
                             .where(Snapshot.channel_id == ch.id)).all()
        return pd.DataFrame(rows, columns=["day", "video_id", "views"])


def growth(snaps: pd.DataFrame) -> dict:
    """Daily channel views and views gained, plus the videos gaining most in the latest 7 days.

    A video missing on a day (not yet published or not fetched) carries its last known count forward.
    """
    if snaps.empty or snaps["day"].nunique() < 2:
        return {"daily": pd.DataFrame(columns=["date", "total_views", "views_gained"]), "top_recent": pd.DataFrame(),
                "days": int(snaps["day"].nunique()) if not snaps.empty else 0}
    wide = (snaps.pivot_table(index="day", columns="video_id", values="views", aggfunc="max")
            .sort_index())
    wide.index = pd.to_datetime(wide.index)
    wide = wide.reindex(pd.date_range(wide.index.min(), wide.index.max(), freq="D")).ffill().fillna(0)
    total = wide.sum(axis=1)
    daily = pd.DataFrame({"date": total.index, "total_views": total.values, "views_gained": total.diff().values})
    last = wide.index.max()
    week_ago = max(last - pd.Timedelta(days=7), wide.index.min())
    gained = (wide.loc[last] - wide.loc[week_ago]).sort_values(ascending=False)
    top = gained[gained > 0].head(10).rename("views_gained_7d").reset_index().rename(columns={"index": "video_id"})
    return {"daily": daily, "top_recent": top, "days": int(len(wide)), "window_days": int((last - week_ago).days)}
