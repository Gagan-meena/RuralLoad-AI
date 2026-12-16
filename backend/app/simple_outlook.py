"""Mandi arrivals forecast for the simple app (step S7a): the trained model run on real + SYNTHETIC weeks.

1. REAL: CEDA Agri-Market arrivals, Jaipur district, all markets summed per week (data/raw/ceda_api/, tonnes);
   the data ends Nov 2025.
2. SYNTHETIC bridge: every week from the end of the real data up to this week is made from the same week one year
   earlier (real where it exists) x seeded noise (+-15 %, log-normal). Labelled synthetic everywhere.
3. FORECAST: next WEEKS weeks, one week ahead at a time (each prediction feeds the next), with the method the
   real back-test chose per crop (models/forecast_metrics.json, Nov 2024 - Nov 2025): XGBoost
   (models/forecast_xgb.json, features as in backend/ml/train_forecast.py) or the 4-week moving average.
4. LEVEL: forecast average vs the crop's normal week (median of the last 52 weeks) -> busy / normal / quiet.
"""
import json
import random
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from ml import train_forecast as tf

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "ceda_api"
MODELS = ROOT / "models"
CROPS = {"wheat": "Wheat", "mustard": "Mustard", "bajra": "Bajra (Pearl Millet/Cumbu)",
         "onion": "Onion", "potato": "Potato", "tomato": "Tomato"}
NOISE = 0.15
BUSY, QUIET = 1.25, 0.8
SEED = 27


@lru_cache(maxsize=1)
def _real() -> pd.DataFrame:
    """Weekly real arrivals, same shape and gap masking as training (mandi = 'All markets')."""
    frames = []
    for crop in CROPS:
        f = RAW / f"jaipur_{crop}_quantity.csv"
        if f.exists():
            d = pd.read_csv(f, usecols=["t", "cmdty", "qty"], parse_dates=["t"])
            frames.append(pd.DataFrame({"date": d["t"], "mandi": "All markets", "commodity": d["cmdty"],
                                        "arrivals_tonnes": d["qty"]}))
    if not frames:
        return pd.DataFrame()
    raw = pd.concat(frames)
    return tf.mask_gaps(tf.weekly(raw), tf.gap_intervals(raw)).assign(synthetic=False)


@lru_cache(maxsize=1)
def _model():
    import xgboost as xgb
    m = xgb.XGBRegressor()
    m.load_model(MODELS / "forecast_xgb.json")
    return m


@lru_cache(maxsize=1)
def _metrics() -> dict:
    p = MODELS / "forecast_metrics.json"
    return json.loads(p.read_text()) if p.exists() else {}


def _with_synthetic(real: pd.DataFrame, until: pd.Timestamp) -> pd.DataFrame:
    """Append synthetic weeks after the real data, up to `until` (a week-ending Sunday)."""
    out = []
    for comm, g in real.groupby("commodity"):
        s = g.set_index("date")["arrivals_tonnes"].copy()
        rng = random.Random(f"{SEED}-{comm}")
        d = s.index.max() + pd.Timedelta(weeks=1)
        while d <= until:
            base = s.get(d - pd.Timedelta(weeks=52))
            if base is None or pd.isna(base):           # gap a year back: use the 4 weeks around it
                near = s[(s.index >= d - pd.Timedelta(weeks=54)) & (s.index <= d - pd.Timedelta(weeks=50))]
                base = near.median() if near.notna().any() else s.tail(4).mean()
            s.loc[d] = float(base) * float(np.exp(rng.gauss(0, NOISE)))
            d += pd.Timedelta(weeks=1)
        syn = s.index > g["date"].max()
        out.append(pd.DataFrame({"date": s.index, "mandi": "All markets", "commodity": comm,
                                 "arrivals_tonnes": s.values, "synthetic": syn}))
    return pd.concat(out).sort_values(["commodity", "date"]).reset_index(drop=True)


def _next_week(w: pd.DataFrame, comm: str, method: str) -> float:
    """One step: features for the next week (placeholder y) -> model or 4-week moving average."""
    g = w[w["commodity"] == comm]
    nxt = g["date"].max() + pd.Timedelta(weeks=1)
    row = pd.DataFrame({"date": [nxt], "mandi": ["All markets"], "commodity": [comm], "arrivals_tonnes": [0.0]})
    # features() needs every commodity present so the category codes match training
    full = pd.concat([w[["date", "mandi", "commodity", "arrivals_tonnes"]], row]).sort_values(["mandi", "commodity", "date"])
    f = tf.features(full, horizon=1)
    x = f[(f["commodity"] == comm) & (f["date"] == nxt)]
    if method == "xgboost":
        return float(np.expm1(_model().predict(x[tf.FEATS]))[0].clip(0))
    return float(x["roll4"].iloc[0])


@lru_cache(maxsize=8)
def forecast(today: date, weeks: int = 4) -> dict:
    """Cached per day: the inputs only change when the week changes."""
    return _forecast(today, weeks)


def _forecast(today: date, weeks: int) -> dict:
    real = _real()
    if real.empty:
        return {"available": False, "crops": [], "note": "CEDA arrivals not found in data/raw/ceda_api"}
    this_week = pd.Timestamp(today) + pd.offsets.Week(weekday=6, n=0)    # the Sunday ending this week
    w = _with_synthetic(real, this_week)
    per = _metrics().get("per_commodity", {})
    crops = []
    for crop, comm in CROPS.items():
        if comm not in set(w["commodity"]):
            continue
        method = per.get(comm, {}).get("use", "moving_average_4w")
        method = "xgboost" if method == "xgboost" else "moving_average_4w"
        ww, preds = w, []
        for _ in range(weeks):
            p = _next_week(ww, comm, method)
            nxt = ww[ww["commodity"] == comm]["date"].max() + pd.Timedelta(weeks=1)
            preds.append({"week_ending": nxt.date().isoformat(), "tonnes": round(p)})
            ww = pd.concat([ww, pd.DataFrame({"date": [nxt], "mandi": ["All markets"], "commodity": [comm],
                                              "arrivals_tonnes": [p], "synthetic": [True]})])
        g = w[w["commodity"] == comm]
        normal = float(g.tail(52)["arrivals_tonnes"].median())
        avg = float(np.mean([p["tonnes"] for p in preds]))
        ratio = avg / normal if normal else None
        crops.append({"crop": crop, "method": method, "model_wape": per.get(comm, {}).get("wape", {}).get(method),
                      "weeks": preds, "avg_tonnes_per_week": round(avg), "normal_tonnes_per_week": round(normal),
                      "ratio": round(ratio, 2) if ratio else None,
                      "level": None if ratio is None else "busy" if ratio >= BUSY else "quiet" if ratio <= QUIET else "normal",
                      "last_4_weeks": [round(v) for v in g.tail(4)["arrivals_tonnes"]]})
    crops.sort(key=lambda c: -(c["ratio"] or 0))
    return {"available": True, "synthetic": True, "crops": crops, "weeks": weeks,
            "real_data_until": real["date"].max().date().isoformat(),
            "synthetic_weeks": int(w[w["commodity"] == "Onion"]["synthetic"].sum()),
            "source": "CEDA Agri-Market arrivals, Jaipur district (real to Nov 2025) + synthetic weeks after it",
            "tested": "1-week-ahead error (WAPE) on real Nov 2024 – Nov 2025 data, per crop",
            "note": "Demo forecast: synthetic recent weeks made from real past seasons; the model and its error are real."}
