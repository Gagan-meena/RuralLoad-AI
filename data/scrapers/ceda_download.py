"""Bulk-download CEDA Agri-Market data through the site's "Download Data" popup, one year at a time.

For every district x crop x data type x 12-month window it fills the popup, clicks
"Download CSV", and keeps (a) the JSON the page receives from POST /api/quantities or
/api/prices, with the request body that produced it, and (b) the CSV the site downloads.
Afterwards the yearly JSON files are combined into one CSV per district + crop + type.

Output (default data/raw/ceda_api/):
    <district>_<crop>_<type>_<YYYY-MM>_<YYYY-MM>.json / .csv     one per window
    <district>_<crop>_<type>.csv                                  combined

Setup once (repo root):  uv sync && uv run python -m playwright install chromium
Run:
    uv run python data/scrapers/ceda_download.py --crops wheat --start 2024-12-01 --headed   # one window
    uv run python data/scrapers/ceda_download.py                                              # 2001-2025, 6 crops
    uv run python data/scrapers/ceda_download.py --districts Jaipur Ajmer --prices
Re-running skips windows already saved. One request at a time with a pause (be polite).

Two modes (--mode):
    api (default)  after the page loads with your signed-in session, POST /api/quantities directly
                   (the same request the popup sends). The API returns at most 1,000 rows,
                   newest first, so any window that hits the cap is split in half until complete.
    popup          drive the Download Data popup (its date field rejects older start dates).

First run: CEDA asks for an email, organisation and agreement to its privacy policy and terms
before the first download. Run once with --headed and fill that form yourself in the browser
window; the script waits, then continues. The session is kept in --profile, so later runs
(also headless) do not ask again. --email/--org fill the first step for you; the OTP is
always typed by you in the browser window.
"""
import argparse
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

URL = "https://agmarknet.ceda.ashoka.edu.in/"
ROOT = Path(__file__).resolve().parents[2]
CROPS = {  # key -> (Category, Commodity) exactly as labelled in the popup
    "wheat": ("Food grains", "Wheat"),
    "bajra": ("Food grains", "Bajra (Pearl Millet/Cumbu)"),
    "mustard": ("Oil Seeds", "Mustard"),
    "onion": ("Vegetables and Spices", "Onion"),
    "potato": ("Vegetables and Spices", "Potato"),
    "tomato": ("Vegetables and Spices", "Tomato"),
}
TYPES = {"quantity": ("Quantity", "quantities"), "price": ("Price", "prices")}  # key -> (button, endpoint)
TIMEOUT_S = 180
API_CAP = 1000  # rows per /api response; a full page means data was cut off
REGISTER_WAIT_S = 600


class Capture:
    """Every POST /api/quantities|prices JSON response, numbered in arrival order."""

    def __init__(self):
        self.seq = 0
        self.hits = []

    def on_response(self, resp):
        m = re.search(r"/api/(quantities|prices)/?$", resp.url)
        if not m or resp.request.method != "POST":
            return
        try:
            body = resp.json()
        except Exception:
            return
        try:
            req = json.loads(resp.request.post_data or "null")
        except ValueError:
            req = resp.request.post_data
        self.seq += 1
        self.hits.append({"seq": self.seq, "endpoint": m.group(1), "status": resp.status,
                          "request": req, "response": body})

    def wait_new(self, page, endpoint, after, timeout_s=TIMEOUT_S):
        end = time.time() + timeout_s
        while time.time() < end:
            new = [h for h in self.hits if h["seq"] > after and h["endpoint"] == endpoint]
            if new:
                return new[-1]
            if no_data_visible(page):
                return None
            page.wait_for_timeout(500)  # lets Playwright deliver events while we wait
        return None


# ---------- page helpers ----------
def no_data_visible(page):
    t = page.get_by_text("No Data Available", exact=True)
    return t.count() > 0 and t.first.is_visible()


def dismiss_no_data(page):
    if no_data_visible(page):
        page.get_by_role("button", name="OK").first.click()
        page.wait_for_timeout(500)
        return True
    return False


def form_visible(page):
    """CEDA's sign-in dialog: the 'Input Details' form or the OTP step that follows it."""
    for loc in (page.get_by_text("Input Details", exact=True), page.get_by_text(re.compile(r"\bOTP\b", re.I))):
        if loc.count() and any(loc.nth(i).is_visible() for i in range(loc.count())):
            return True
    return False


def fill_details(page, email, org):
    """Fill email + organisation and tick the terms box (only when the user passed --email/--org)."""
    dlg = page.locator("div").filter(has=page.get_by_text("Input Details", exact=True)) \
        .filter(has=page.locator("input[type=checkbox]")).last
    fields = dlg.locator("input:not([type=checkbox])")
    fields.nth(0).fill(email)
    fields.nth(1).fill(org)
    box = dlg.locator("input[type=checkbox]").first
    if not box.is_checked():
        box.check()
    dlg.get_by_role("button", name="Submit").click()
    print(f">>> Submitted email + organisation ({org}).", flush=True)


def wait_for_registration(page, a):
    """CEDA's one-time sign-in. Email/organisation come from --email/--org; the OTP is always typed by the user."""
    if not a.headed:
        raise SystemExit(
            "\nCEDA asks for your email, organisation, terms and an OTP before downloading.\n"
            "Run once with --headed (optionally --email ... --org ...) and type the OTP in the browser window.\n"
            f"Your session is then kept in {a.profile} for later (headless) runs.")
    if a.email and a.org:
        fill_details(page, a.email, a.org)
        page.wait_for_timeout(2000)
        msg = "Type the OTP from your email in the browser window and submit it."
    else:
        msg = "Fill in your email + organisation, tick the terms, Submit, then enter the OTP."
    print(f"\n>>> {msg}\n>>> Waiting up to {REGISTER_WAIT_S // 60} minutes ...", flush=True)
    end = time.time() + REGISTER_WAIT_S
    while form_visible(page):
        if time.time() > end:
            raise SystemExit("Sign-in not finished in time; run again.")
        page.wait_for_timeout(1000)
    print(">>> Sign-in dialog closed, continuing.", flush=True)
    page.wait_for_timeout(2000)


def request_window(page, box, cap, downloads, endpoint, a):
    """Click Download CSV; return (api hit or None, download or None)."""
    for attempt in range(2):
        before, n_dl = cap.seq, len(downloads)
        box.get_by_text("Download CSV", exact=True).click()
        page.wait_for_timeout(2000)
        if form_visible(page):
            wait_for_registration(page, a)
            if cap.seq == before and len(downloads) == n_dl:
                box = open_popup(page)
                continue  # click again now that the session is registered
        hit = cap.wait_new(page, endpoint, before)
        end = time.time() + (30 if hit else 5)
        while len(downloads) == n_dl and time.time() < end:
            page.wait_for_timeout(500)
        return hit, (downloads[-1] if len(downloads) > n_dl else None)
    return None, None


def popup(page):
    """The innermost div holding the popup title and its Download CSV button."""
    return (page.locator("div").filter(has=page.get_by_text("Data Download", exact=True))
            .filter(has=page.get_by_text("Download CSV", exact=True)).last)


def open_popup(page):
    dismiss_no_data(page)
    if page.get_by_text("Download CSV", exact=True).count() and \
            page.get_by_text("Download CSV", exact=True).first.is_visible():
        return popup(page)
    page.get_by_text("Download Data", exact=True).first.click()
    page.get_by_text("Download CSV", exact=True).first.wait_for(timeout=30000)
    return popup(page)


def select(box, index, label, timeout_s=30):
    """select_option on the index-th <select>, waiting until `label` has loaded as an option."""
    sel = box.locator("select").nth(index)
    end = time.time() + timeout_s
    while label not in [o.strip() for o in sel.locator("option").all_inner_texts()]:
        if time.time() > end:
            raise PWTimeout(f"option '{label}' never appeared in select #{index}")
        time.sleep(0.5)
    sel.select_option(label=label)
    time.sleep(0.5)


def set_date(box, index, d: date):
    inp = box.locator("input[placeholder='MM/DD/YYYY']").nth(index)
    text = d.strftime("%m/%d/%Y")
    inp.click()
    inp.fill(text)
    inp.press("Enter")
    if inp.input_value() != text:  # controlled input ignored fill: type it key by key
        inp.click(click_count=3)
        inp.press_sequentially(text, delay=50)
        inp.press("Enter")
    box.get_by_text("Data Download", exact=True).click()  # close the calendar
    if inp.input_value() != text:
        raise PWTimeout(f"date field #{index} shows {inp.input_value()!r}, wanted {text}")


def fill_popup(page, box, state, district, crop, dtype, start, end):
    category, commodity = CROPS[crop]
    select(box, 0, category)
    select(box, 1, commodity)
    select(box, 2, state)
    select(box, 3, district)
    set_date(box, 0, start)
    set_date(box, 1, end)
    box.get_by_role("button", name=TYPES[dtype][0], exact=True).click()


# ---------- windows and files ----------
def windows(start: date, end: date):
    """Non-overlapping 12-month windows: start..start+1y-1d, the last one clipped to `end`."""
    s = start
    while s <= end:
        e = min(s.replace(year=s.year + 1) - timedelta(days=1), end)
        yield s, e
        s = e + timedelta(days=1)


def records(obj):
    """First list of dicts anywhere in a JSON response."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        return obj
    if isinstance(obj, dict):
        for v in obj.values():
            r = records(v)
            if r:
                return r
    return None


def combine(out, stem):
    frames = []
    for f in sorted(out.glob(f"{stem}_[0-9][0-9][0-9][0-9]-[0-9][0-9]_*.json")):
        rows = records(json.loads(f.read_text())["response"])
        if rows:
            frames.append(pd.json_normalize(rows))
    if not frames:
        return 0
    df = pd.concat(frames, ignore_index=True).drop_duplicates()
    date_col = next((c for c in df.columns if c.lower() in ("t", "date", "month") or "date" in c.lower()), None)
    if date_col:
        df = df.sort_values(date_col)
    df.to_csv(out / f"{stem}.csv", index=False)
    return len(df)


# ---------- api mode ----------
def api(page, method, path, body=None):
    js = """([m, p, b]) => fetch(p, {method: m, credentials: 'include',
              headers: b ? {'Content-Type': 'application/json'} : {},
              body: b ? JSON.stringify(b) : undefined})
            .then(async r => ({status: r.status, json: await r.json().catch(() => null)}))"""
    for wait_s in (10, 30, 60, None):  # retry short outages with backoff
        try:
            r = page.evaluate(js, [method, path, body])
            if r["status"] == 200:
                return r["json"]
            err = f"HTTP {r['status']}"
        except Exception as ex:  # e.g. "Failed to fetch" while the site is down
            err = str(ex).splitlines()[0]
        if wait_s is None:
            raise RuntimeError(f"{method} {path} -> {err}")
        print(f"    {err}; retrying in {wait_s}s", flush=True)
        time.sleep(wait_s)


def lookup_id(page, path, kind, name):
    """Find the id of the entry whose some text field equals `name` (case-insensitive)."""
    rows = records(api(page, "GET", path)) or []
    for r in rows:
        if any(isinstance(v, str) and v.strip().lower() == name.lower() for v in r.values()):
            for key in (f"{kind}_id", f"census_{kind}_id", "id"):
                if key in r:
                    return r[key]
    names = sorted({v for r in rows for k, v in r.items() if isinstance(v, str) and "name" in k or k == kind})[:40]
    raise SystemExit(f"{kind} '{name}' not found via {path}; some options: {names}")


def fetch_rows(page, base, s, e, pause, parts):
    """All rows for [s, e]; splits the window while the API returns a full (capped) page."""
    body = base | {"start_date": s.isoformat(), "end_date": e.isoformat()}
    rows = records(api(page, "POST", "/api/quantities" if base["data_type"] == "quantity" else "/api/prices",
                       body)) or []
    time.sleep(pause)
    if len(rows) >= API_CAP and s < e:
        mid = s + (e - s) // 2
        print(f"    {s}..{e}: {len(rows)} rows (cap) -> splitting", flush=True)
        return (fetch_rows(page, base, s, mid, pause, parts)
                + fetch_rows(page, base, mid + timedelta(days=1), e, pause, parts))
    if len(rows) >= API_CAP:
        print(f"    WARNING {s}: a single day still returns {len(rows)} rows; may be incomplete")
    parts.append({"start_date": body["start_date"], "end_date": body["end_date"], "rows": len(rows)})
    return rows


def run_api(page, a, out, wins, dtypes, summary):
    state_id = lookup_id(page, "/api/states", "state", a.state)
    example = None
    for district in a.districts:
        district_id = lookup_id(page, f"/api/districts?state_id={state_id}", "district", district)
        for crop in a.crops:
            commodity_id = lookup_id(page, "/api/commodities", "commodity", CROPS[crop][1])
            print(f"[{district} / {crop}] state_id={state_id} district_id={district_id} "
                  f"commodity_id={commodity_id}", flush=True)
            for dtype in dtypes:
                stem = f"{district.lower().replace(' ', '_')}_{crop}_{dtype}"
                base = {"state_id": state_id, "commodity_id": commodity_id, "district_id": district_id,
                        "data_type": dtype, "chart_type": "datadownload", "calculation_type": "d"}
                for s, e in wins:
                    name = f"{stem}_{s:%Y-%m}_{e:%Y-%m}"
                    if (out / f"{name}.json").exists():
                        summary.append((name, "skipped (exists)"))
                        continue
                    parts = []
                    try:
                        rows = fetch_rows(page, base, s, e, a.pause, parts)
                    except Exception as ex:  # network hiccup or HTTP error: log and move on
                        print(f"  {name}: error {ex}")
                        summary.append((name, "error"))
                        continue
                    hit = {"request": base | {"start_date": s.isoformat(), "end_date": e.isoformat()},
                           "parts": parts, "window": {"start": s.isoformat(), "end": e.isoformat()},
                           "response": {"data": rows}}
                    (out / f"{name}.json").write_text(json.dumps(hit, ensure_ascii=False))
                    print(f"  {name}: {len(rows)} rows in {len(parts)} request(s)", flush=True)
                    summary.append((name, f"ok {len(rows)} rows"))
                    example = example or hit["request"]
                n = combine(out, stem)
                print(f"combined {stem}.csv: {n} rows", flush=True)
    return example


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", default="Rajasthan")
    ap.add_argument("--districts", nargs="+", default=["Jaipur"])
    ap.add_argument("--crops", nargs="+", default=list(CROPS), choices=list(CROPS))
    ap.add_argument("--start", default="2001-12-01", help="YYYY-MM-DD, first window start")
    ap.add_argument("--end", default="2025-10-30", help="YYYY-MM-DD, latest data on the site")
    ap.add_argument("--prices", action="store_true", help="also download prices")
    ap.add_argument("--out", default=str(ROOT / "data/raw/ceda_api"))
    ap.add_argument("--mode", choices=["api", "popup"], default="api")
    ap.add_argument("--headed", action="store_true", help="show the browser (needed for the first run)")
    ap.add_argument("--email", help="fills CEDA's one-time sign-in form (OTP is still typed by you)")
    ap.add_argument("--org", help="organisation for CEDA's sign-in form")
    ap.add_argument("--profile", default=str(ROOT / "data/scrapers/.ceda_profile"),
                    help="browser profile dir that keeps your CEDA session (git-ignored)")
    ap.add_argument("--pause", type=float, default=3.0, help="seconds between requests")
    a = ap.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    wins = list(windows(date.fromisoformat(a.start), date.fromisoformat(a.end)))
    dtypes = ["quantity"] + (["price"] if a.prices else [])
    cap, summary, example = Capture(), [], None

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(a.profile, headless=not a.headed, accept_downloads=True,
                                                   viewport={"width": 1600, "height": 900})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        downloads = []
        page.on("response", cap.on_response)
        page.on("download", downloads.append)
        page.goto(URL, wait_until="domcontentloaded", timeout=120000)
        page.get_by_text("Download Data", exact=True).first.wait_for(timeout=60000)
        page.wait_for_timeout(5000)

        if a.mode == "api":
            example = run_api(page, a, out, wins, dtypes, summary)
            a.districts = []  # popup loop below is skipped
        for district in a.districts:
            for crop in a.crops:
                for dtype in dtypes:
                    stem = f"{district.lower().replace(' ', '_')}_{crop}_{dtype}"
                    for s, e in wins:
                        name = f"{stem}_{s:%Y-%m}_{e:%Y-%m}"
                        if (out / f"{name}.json").exists():
                            summary.append((name, "skipped (exists)"))
                            continue
                        print(f"{name} ...", flush=True)
                        try:
                            box = open_popup(page)
                            fill_popup(page, box, a.state, district, crop, dtype, s, e)
                            hit, dl = request_window(page, box, cap, downloads, TYPES[dtype][1], a)
                        except PWTimeout as ex:
                            print(f"  error: {ex}")
                            summary.append((name, "error"))
                            dismiss_no_data(page)
                            page.keyboard.press("Escape")
                            time.sleep(a.pause)
                            continue
                        if dl:
                            dl.save_as(out / f"{name}.csv")
                        if hit is None:
                            status = "no data" if dismiss_no_data(page) else "timed out"
                            print(f"  {status}")
                            summary.append((name, status))
                        else:
                            hit["window"] = {"start": s.isoformat(), "end": e.isoformat()}
                            (out / f"{name}.json").write_text(json.dumps(hit, indent=1, ensure_ascii=False))
                            n = len(records(hit["response"]) or [])
                            print(f"  saved {n} records{' + csv' if dl else ''}")
                            summary.append((name, f"ok {n} records"))
                            example = example or hit["request"]
                        time.sleep(a.pause)
                    n = combine(out, stem)
                    print(f"combined {stem}.csv: {n} rows")
        ctx.close()

    print("\nSummary")
    for name, status in summary:
        print(f"  {name:55s} {status}")
    if example is not None:
        print("\nExample request body (for calling the API directly later):")
        print(json.dumps(example, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
