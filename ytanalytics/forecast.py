"""Two honest forecasts.

1. ``VideoModel``: how a *planned* video is likely to do compared with this
   channel's typical video, from its format, title and category. It predicts
   relative performance (see ``analysis``), not raw views: with a single download
   of lifetime views, a video's age and the channel's growth can't be told apart,
   so a raw "views after N days" curve would be guesswork. The expected views are
   then that multiplier times what the channel's recent videos of the same format
   actually have. Cross-validated error is reported with every prediction.
2. ``channel_projection``: next 30 days of channel views from stored daily
   snapshots (real growth): the recent daily average carried forward, with a
   95% interval.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import KFold, cross_val_predict

MIN_VIDEOS = 20


@dataclass
class VideoModel:
    model: RidgeCV
    columns: list[str]
    categories: list[str]
    mdape: float          # median absolute % error of the multiplier in cross-validation
    baseline_mdape: float  # same error when always predicting "typical" (1.0), for comparison
    q10: float            # residual quantiles (log scale) for the range
    q90: float
    n: int
    reference: dict       # format -> (median views, median age in days, videos) of recent videos

    @classmethod
    def fit(cls, d: pd.DataFrame) -> VideoModel | None:
        m = d.dropna(subset=["performance"])
        if len(m) < MIN_VIDEOS:
            return None
        cats = sorted(c for c, n in m["category"].value_counts().items() if n >= 5)
        X = cls._matrix(m, cats)
        y = np.log(m["performance"].astype(float).values)
        model = RidgeCV(alphas=np.logspace(-2, 2, 9))
        pred = cross_val_predict(model, X, y, cv=KFold(5, shuffle=True, random_state=0))
        resid = y - pred
        mdape = float(np.median(np.abs(np.exp(pred) - np.exp(y)) / np.exp(y)))
        base = float(np.median(np.abs(1 - np.exp(y)) / np.exp(y)))
        model.fit(X, y)
        ref = {}
        for fmt, g in m.groupby("format"):
            recent = g.sort_values("published_at").tail(10)
            ref[fmt] = (float(recent["views"].median()), float(recent["age_days"].median()), int(len(recent)))
        return cls(model, list(X.columns), cats, mdape, base, float(np.quantile(resid, 0.1)),
                   float(np.quantile(resid, 0.9)), len(m), ref)

    @staticmethod
    def _matrix(m: pd.DataFrame, cats: list[str]) -> pd.DataFrame:
        X = pd.DataFrame({
            "is_short": m["is_short"].astype(float),
            "title_has_number": m["title_has_number"].astype(float),
            "title_is_question": m["title_is_question"].astype(float),
            "title_has_brackets": m["title_has_brackets"].astype(float),
        }, index=m.index)
        for c in cats[1:]:  # first category is the baseline
            X[f"cat_{c}"] = (m["category"] == c).astype(float)
        return X

    def predict(self, title: str, is_short: bool, category: str) -> dict:
        row = pd.DataFrame({"is_short": [is_short], "category": [category],
                            "title_has_number": [any(ch.isdigit() for ch in title)],
                            "title_is_question": ["?" in title],
                            "title_has_brackets": [any(ch in title for ch in "[(")]})
        X = self._matrix(row, self.categories)[self.columns]
        mid = float(self.model.predict(X)[0])
        fmt = "Short" if is_short else "Long-form"
        out = {"multiplier": float(np.exp(mid)), "low": float(np.exp(mid + self.q10)),
               "high": float(np.exp(mid + self.q90)), "format": fmt}
        if fmt in self.reference:
            views, age, n = self.reference[fmt]
            out.update(reference_views=views, reference_age_days=age, reference_videos=n,
                       expected_views=round(views * out["multiplier"]), expected_low=round(views * out["low"]),
                       expected_high=round(views * out["high"]))
        return out

    def effects(self) -> pd.DataFrame:
        """Model coefficients as multipliers, e.g. 1.25 = 25% more views than typical."""
        return pd.DataFrame({"feature": self.columns, "multiplier": np.exp(self.model.coef_)})


def channel_projection(daily: pd.DataFrame, horizon: int = 30, window: int = 14) -> dict | None:
    """Run-rate projection from stored daily snapshots: the average of the last ``window`` days, carried forward.

    A straight-line trend would turn one viral video into a promise of endless growth, so the projection is flat
    at the recent average, with a 95% interval from the day-to-day spread. Needs ``window`` days of data.
    """
    s = daily.dropna(subset=["views_gained"]).tail(window)
    if len(s) < window:
        return None
    level = float(s["views_gained"].mean())
    sd = float(s["views_gained"].std(ddof=1))
    se_mean = sd / np.sqrt(len(s))
    dates = pd.date_range(s["date"].max() + pd.Timedelta(days=1), periods=horizon, freq="D")
    total = level * horizon
    # total = sum of future days: uncertainty from both daily noise and the estimated level
    total_sd = np.sqrt(horizon * sd ** 2 + (horizon * se_mean) ** 2)
    return {"daily": pd.DataFrame({"date": dates, "views": level, "low": max(level - 1.96 * sd, 0),
                                   "high": level + 1.96 * sd}),
            "total": total, "total_low": max(total - 1.96 * total_sd, 0), "total_high": total + 1.96 * total_sd,
            "level": level, "window_days": window}
