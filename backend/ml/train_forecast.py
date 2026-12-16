"""Train a weekly mandi-arrivals forecast (XGBoost, GPU if available) and compare it with
the moving-average baseline. Arrivals are a proxy for how much freight a mandi will pull in.

Input: one or more AGMARKNET / CEDA CSV exports (a file, a folder of CSVs, or a glob).
Columns are detected by name (date / market|mandi / commodity / arrival); override with
--date-col --mandi-col --commodity-col --arrivals-col if detection fails.

Usage (from the repo root):
    uv run python backend/ml/train_forecast.py data/raw/agmarknet/            # real data
    uv run python backend/ml/train_forecast.py --selftest                     # pipeline check, SYNTHETIC
Options: --device cuda|cpu  --test-weeks 12  --horizon 1

Writes models/forecast_xgb.json and models/forecast_metrics.json. Per RULES.md the model is
only marked `use_in_app: true` if it beats the moving average on the held-out weeks.
"""
import argparse
import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "models"
LAGS = [1, 2, 3, 4, 8, 13, 26, 52]


# ---------- loading ----------
def _find(cols, *keys, exact=(), avoid=()):
    """Exact names first (e.g. CEDA's `t`, `cmdty`, `market_name`, `qty`), then substring match."""
    for c in cols:
        if c.lower() in exact:
            return c
    for c in cols:
        lc = c.lower()
        if any(k in lc for k in keys) and not any(a in lc for a in avoid):
            return c
    return None


def _dates(s):
    """ISO dates (CEDA) first; fall back to day-first (AGMARKNET's 30/10/2025)."""
    d = pd.to_datetime(s, errors="coerce", format="ISO8601")
    return d if d.notna().mean() > 0.9 else pd.to_datetime(s, errors="coerce", dayfirst=True)


def load(paths, a):
    files = []
    for p in paths:
        pp = Path(p)
        files += sorted(pp.rglob("*.csv")) if pp.is_dir() else [Path(f) for f in glob.glob(p)]
    if not files:
        sys.exit(f"No CSV files found in {paths}")
    frames = []
    for f in files:
        df = pd.read_csv(f, low_memory=False)
        cols = list(df.columns)
        c_date = a.date_col or _find(cols, "date", exact=("t", "date", "reported_date"))
        c_mandi = a.mandi_col or _find(cols, "market", "mandi", "apmc", exact=("market_name", "market", "mandi"),
                                       avoid=("id", "code"))
        c_comm = a.commodity_col or _find(cols, "commodity", exact=("cmdty", "commodity"), avoid=("id", "code"))
        c_arr = a.arrivals_col or _find(cols, "arrival", "quantity", "qty", exact=("qty", "arrivals"),
                                        avoid=("id", "price"))
        if not all([c_date, c_mandi, c_comm, c_arr]):
            sys.exit(f"{f}: could not detect columns in {cols}. Pass --date-col etc.")
        part = pd.DataFrame({
            "date": _dates(df[c_date]),
            "mandi": df[c_mandi].astype(str).str.strip().str.title(),
            "commodity": df[c_comm].astype(str).str.strip().str.title(),
            "arrivals_tonnes": pd.to_numeric(df[c_arr], errors="coerce"),
        })
        part = part.dropna()
        per_month = part.groupby(["mandi", "commodity", part["date"].dt.to_period("M")]).size()
        if len(part) and (part["date"].dt.day == 1).all() and per_month.max() == 1:
            print(f"skipped {f.name}: monthly totals; weekly training needs daily data "
                  "(monthly values would become one spike week + empty weeks)")
            continue
        frames.append(part)
        print(f"loaded {f.name}: {len(part):,} rows  [{c_date} | {c_mandi} | {c_comm} | {c_arr}]")
        if len(df) in (1000, 5000, 10000):
            print(f"  WARNING: exactly {len(df):,} rows - the download was probably cut off at a page limit")
    if not frames:
        sys.exit("No daily data left to train on.")
    df = pd.concat(frames).dropna()
    n = len(df)
    df = df.drop_duplicates()  # overlapping downloads must not double-count arrivals
    if len(df) < n:
        print(f"dropped {n - len(df):,} duplicate rows across files")
    for c, a_, b_ in gap_intervals(df):
        print(f"note: {c}: no reports from any market {a_.date()} .. {b_.date()} "
              f"({(b_ - a_).days} days) - treated as missing, not zero")
    span_days = (df["date"].max() - df["date"].min()).days
    if span_days < 2 * 365:
        print(f"WARNING: only {span_days} days of history. Arrivals are seasonal (rabi harvest Mar-Jun); "
              "with < 2 years the model cannot learn the season. Download 3+ years for a real result.")
    return df[df["arrivals_tonnes"] >= 0]


GAP_DAYS = 60  # no report from any market this long = a hole in the source, not zero arrivals


def gap_intervals(df):
    """(commodity, last report before, first report after) for every source gap > GAP_DAYS."""
    out = []
    for c, g in df.groupby("commodity"):
        days = g["date"].drop_duplicates().sort_values().reset_index(drop=True)
        diff = days.diff().dt.days
        for i in diff[diff > GAP_DAYS].index:
            out.append((c, days[i - 1], days[i]))
    return out


def mask_gaps(w, gaps):
    """Weeks inside a source gap become NaN so they are neither targets nor fake-zero lags."""
    w = w.copy()
    for c, a_, b_ in gaps:
        inside = (w["commodity"] == c) & (w["date"] > a_ + pd.Timedelta(days=6)) & (w["date"] < b_)
        w.loc[inside, "arrivals_tonnes"] = np.nan
    return w


def selftest_data(seed=0):
    """SYNTHETIC weekly-seasonal arrivals, only to check the pipeline runs end to end."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2019-01-01", "2024-12-31", freq="D")
    rows = []
    for m in ["Muhana", "Chomu", "Phulera"]:
        for c, peak in [("Wheat", 15), ("Mustard", 10), ("Onion", 45)]:
            base = rng.uniform(20, 80)
            woy = dates.isocalendar().week.to_numpy().astype(int)
            season = 1 + 0.8 * np.exp(-((woy - peak) % 52) ** 2 / 30)
            val = base * season * (1 + 0.05 * (dates.year - 2019)) * rng.lognormal(0, 0.3, len(dates))
            rows.append(pd.DataFrame({"date": dates, "mandi": m, "commodity": c, "arrivals_tonnes": val}))
    return pd.concat(rows)


# ---------- features ----------
def weekly(df):
    w = (df.set_index("date").groupby(["mandi", "commodity"])["arrivals_tonnes"]
           .resample("W").sum().reset_index())
    return w.sort_values(["mandi", "commodity", "date"])


def features(w, horizon):
    """Target = this week's arrivals; every feature uses only weeks at least `horizon` back."""
    w = w.copy()
    g = w.groupby(["mandi", "commodity"])["arrivals_tonnes"]
    w["y"] = w["arrivals_tonnes"]
    base = g.shift(horizon)  # last value known at forecast time
    for L in LAGS:
        w[f"lag_{L}"] = g.shift(horizon + L - 1)
    w["roll4"] = base.groupby([w["mandi"], w["commodity"]]).transform(lambda s: s.rolling(4, min_periods=2).mean())
    w["roll12"] = base.groupby([w["mandi"], w["commodity"]]).transform(lambda s: s.rolling(12, min_periods=4).mean())
    w["week"] = w["date"].dt.isocalendar().week.astype(int)
    w["month"] = w["date"].dt.month
    w["wsin"], w["wcos"] = np.sin(2 * np.pi * w["week"] / 52), np.cos(2 * np.pi * w["week"] / 52)
    w["mandi_c"] = w["mandi"].astype("category").cat.codes
    w["comm_c"] = w["commodity"].astype("category").cat.codes
    w["ma_baseline"] = w["roll4"]
    w["seasonal_baseline"] = w["lag_52"]  # same week last year
    return w.dropna(subset=["y", "lag_1", "lag_4", "roll4"])


FEATS = [f"lag_{L}" for L in LAGS] + ["roll4", "roll12", "week", "month", "wsin", "wcos", "mandi_c", "comm_c"]


# ---------- evaluation ----------
def per_commodity(te, pred):
    """WAPE per commodity and the method the app should use for it (the lowest WAPE wins)."""
    t = te.assign(pred_xgb=pred)
    out = {}
    for c, g in t.groupby("commodity"):
        total = max(g["y"].sum(), 1e-9)
        scores = {"xgboost": (g["y"] - g["pred_xgb"]).abs().sum() / total,
                  "moving_average_4w": (g["y"] - g["ma_baseline"]).abs().sum() / total,
                  "same_week_last_year": (g["y"] - g["seasonal_baseline"]).abs().sum() / total}
        out[c] = {"wape": {k: round(float(v), 3) for k, v in scores.items()},
                  "use": min(scores, key=scores.get), "test_weeks": int(len(g))}
    return out


# ---------- train ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--test-weeks", type=int, default=52, help="held-out weeks; 52 covers a full season")
    ap.add_argument("--level", choices=["market", "district"], default="market",
                    help="district = sum all markets per commodity (freight demand for the cluster)")
    ap.add_argument("--horizon", type=int, default=1, help="weeks ahead")
    ap.add_argument("--min-weeks", type=int, default=30, help="drop mandi/commodity series shorter than this")
    for c in ("date", "mandi", "commodity", "arrivals"):
        ap.add_argument(f"--{c}-col")
    a = ap.parse_args()

    import xgboost as xgb

    raw = selftest_data() if a.selftest else load(a.paths, a)
    if a.level == "district":
        raw = raw.assign(mandi="All markets")
    w = mask_gaps(weekly(raw), gap_intervals(raw))
    counts = w.groupby(["mandi", "commodity"])["date"].transform("size")
    w = w[counts >= a.min_weeks]
    print(f"{w[['mandi', 'commodity']].drop_duplicates().shape[0]} series, {len(w):,} weekly rows, "
          f"{w['date'].min().date()} .. {w['date'].max().date()}")
    d = features(w, a.horizon)
    cutoff = d["date"].max() - pd.Timedelta(weeks=a.test_weeks)
    tr, te = d[d["date"] <= cutoff], d[(d["date"] > cutoff) & d["seasonal_baseline"].notna()]
    if tr.empty or te.empty:
        sys.exit("Not enough history for the train/test split; lower --test-weeks or add data.")

    # log1p target: arrivals are heavy-tailed across mandis
    model = xgb.XGBRegressor(n_estimators=3000, learning_rate=0.03, max_depth=8, subsample=0.8,
                             colsample_bytree=0.8, min_child_weight=5, reg_lambda=1.0,
                             tree_method="hist", device=a.device, early_stopping_rounds=100,
                             eval_metric="mae")
    val_cut = cutoff - pd.Timedelta(weeks=a.test_weeks)
    fit, val = tr[tr["date"] <= val_cut], tr[tr["date"] > val_cut]
    model.fit(fit[FEATS], np.log1p(fit["y"]), eval_set=[(val[FEATS], np.log1p(val["y"]))], verbose=200)

    pred = np.expm1(model.predict(te[FEATS])).clip(0)
    mae = lambda p: float(np.mean(np.abs(te["y"] - p)))  # noqa: E731
    wape = lambda p: float(np.sum(np.abs(te["y"] - p)) / max(np.sum(te["y"]), 1e-9))  # noqa: E731
    mae_xgb, mae_ma, mae_sn = mae(pred), mae(te["ma_baseline"]), mae(te["seasonal_baseline"])
    metrics = {
        "data": "SYNTHETIC selftest" if a.selftest else [str(p) for p in a.paths],
        "level": a.level, "horizon_weeks": a.horizon, "test_weeks": a.test_weeks,
        "test_period": [str(te["date"].min().date()), str(te["date"].max().date())],
        "train_rows": len(tr), "test_rows": len(te), "device": a.device,
        "best_iteration": int(model.best_iteration),
        "mae_tonnes_per_week": {"xgboost": round(mae_xgb, 2), "moving_average_4w": round(mae_ma, 2),
                                "same_week_last_year": round(mae_sn, 2)},
        "wape": {"xgboost": round(wape(pred), 4), "moving_average_4w": round(wape(te["ma_baseline"]), 4),
                 "same_week_last_year": round(wape(te["seasonal_baseline"]), 4)},
        "use_in_app": mae_xgb < min(mae_ma, mae_sn),
        "per_commodity": per_commodity(te, pred),
        "mandis": sorted(d["mandi"].unique().tolist())[:50],
        "commodities": sorted(d["commodity"].unique().tolist())[:50],
    }
    OUT.mkdir(exist_ok=True)
    model.save_model(OUT / "forecast_xgb.json")
    (OUT / "forecast_metrics.json").write_text(json.dumps(metrics, indent=1))
    te.assign(pred_xgb=pred)[["date", "mandi", "commodity", "y", "ma_baseline", "seasonal_baseline", "pred_xgb"]] \
        .to_csv(OUT / "forecast_test_predictions.csv", index=False)
    print(json.dumps({k: metrics[k] for k in ("test_period", "mae_tonnes_per_week", "wape", "use_in_app")}, indent=1))
    print("per commodity (WAPE, lower is better):")
    for c, r in metrics["per_commodity"].items():
        w = r["wape"]
        print(f"  {c[:28]:28s} xgb {w['xgboost']:.3f}  ma {w['moving_average_4w']:.3f}  "
              f"last-year {w['same_week_last_year']:.3f}  -> use {r['use']}")
    print(f"Saved model + metrics to {OUT}/")


if __name__ == "__main__":
    main()
