"""Demand forecast baseline: moving average of mandi arrivals.

Input: a CSV of AGMARKNET/CEDA arrivals with columns date, mandi, commodity, arrivals_tonnes
(save the download to data/raw/arrivals.csv). Arrivals are a proxy for freight demand.

Usage (from the repo root):
    uv run python backend/ml/forecast_baseline.py data/raw/arrivals.csv --window 4
Next step: Random Forest / XGBoost on the same weekly table; keep it only if it beats this baseline.
"""
import argparse

import pandas as pd


def weekly(df):
    df["date"] = pd.to_datetime(df["date"])
    return (df.set_index("date").groupby(["mandi", "commodity"])["arrivals_tonnes"]
              .resample("W").sum().reset_index())


def moving_average_backtest(w, window=4):
    w = w.sort_values("date").copy()
    w["forecast"] = w.groupby(["mandi", "commodity"])["arrivals_tonnes"].transform(
        lambda s: s.shift(1).rolling(window).mean())
    w = w.dropna(subset=["forecast"])
    mae = (w["arrivals_tonnes"] - w["forecast"]).abs().mean()
    return w, mae


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--window", type=int, default=4)
    a = ap.parse_args()
    _, mae = moving_average_backtest(weekly(pd.read_csv(a.csv)), a.window)
    print(f"Moving-average ({a.window} weeks) mean absolute error: {mae:.2f} tonnes/week")
