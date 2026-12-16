"""Download CEDA Agri-Market data by driving the website and saving its own API responses.

It opens agmarknet.ceda.ashoka.edu.in in a real browser (Playwright), sets State,
District, dates and Calculation Type, then for each crop sets Category and Commodity.
Every time the page calls /api/quantities and /api/prices, the script keeps the latest
response (the same thing you see in the browser's Network tab) and saves it.

Output per district and crop, in --out (default data/raw/ceda_api/):
    <district>_<crop>_quantities.json   raw response + the request body that produced it
    <district>_<crop>_prices.json
    <district>_<crop>_quantities.csv    flattened table (if the response has a list of records)
    <district>_<crop>_prices.csv

Setup once (repo root):
    uv sync
    uv run playwright install chromium

Run:
    uv run python data/scrapers/ceda_scraper.py                       # Jaipur, 6 crops, 2015 onward
    uv run python data/scrapers/ceda_scraper.py --districts Jaipur Ajmer Tonk --headed
    uv run python data/scrapers/ceda_scraper.py --crops wheat onion --start 2019-01-01

Be polite: one query at a time, a pause between queries. Each query takes ~40 s on this site.
"""
import argparse
import json
import re
import time
from datetime import date
from pathlib import Path

import pandas as pd
from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

URL = "https://agmarknet.ceda.ashoka.edu.in/"
ROOT = Path(__file__).resolve().parents[2]

# crop key -> (Category label, Commodity label) exactly as shown on the site
CROPS = {
    "wheat": ("Food grains", "Wheat"),
    "bajra": ("Food grains", "Bajra (Pearl Millet/Cumbu)"),
    "mustard": ("Oil Seeds", "Mustard"),
    "onion": ("Vegetables and Spices", "Onion"),
    "potato": ("Vegetables and Spices", "Potato"),
    "tomato": ("Vegetables and Spices", "Tomato"),
}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
ENDPOINTS = ("quantities", "prices")
QUERY_TIMEOUT_S = 180


class Capture:
    """Keeps the latest JSON response (and its request body) for each API endpoint."""

    def __init__(self):
        self.seq = 0
        self.latest = {}  # endpoint -> {"seq", "request", "response"}

    def on_response(self, resp):
        url = resp.url
        for ep in ENDPOINTS:
            if url.rstrip("/").endswith(f"/api/{ep}") and resp.request.method == "POST":
                try:
                    body = resp.json()
                except Exception:
                    return
                self.seq += 1
                try:
                    req = json.loads(resp.request.post_data or "null")
                except ValueError:
                    req = resp.request.post_data
                self.latest[ep] = {"seq": self.seq, "status": resp.status, "request": req, "response": body}

    def wait_for(self, ep, after_seq, timeout_s=QUERY_TIMEOUT_S):
        end = time.time() + timeout_s
        while time.time() < end:
            hit = self.latest.get(ep)
            if hit and hit["seq"] > after_seq:
                return hit
            time.sleep(0.5)
        return None


# ---------- page helpers ----------
def field(page, label):
    """The clickable control under a filter label such as 'State' or 'Start Date'."""
    return page.get_by_text(label, exact=True).first.locator("xpath=..")


def dismiss_no_data(page):
    dialog = page.get_by_text("No Data Available", exact=True)
    if dialog.count() and dialog.first.is_visible():
        page.get_by_role("button", name="OK").click()
        return True
    return False


def click_option_below(page, value, anchor_box, timeout_s=10):
    """Click the visible element with exactly `value` that sits closest below the open dropdown."""
    end = time.time() + timeout_s
    while time.time() < end:
        best, best_dy = None, None
        matches = page.get_by_text(value, exact=True)
        for i in range(matches.count()):
            el = matches.nth(i)
            if not el.is_visible():
                continue
            box = el.bounding_box()
            if not box:
                continue
            dy = box["y"] - anchor_box["y"]
            if 0 < dy < 600 and (best_dy is None or dy < best_dy):
                best, best_dy = el, dy
        if best is not None:
            best.click()
            return
        time.sleep(0.5)
    raise PWTimeout(f"option '{value}' not found in the open list")


def choose(page, label, value):
    """Open a filter dropdown, search for `value` and click the exact option."""
    dismiss_no_data(page)
    ctrl = field(page, label)
    ctrl.click()
    anchor = ctrl.bounding_box()
    search = page.get_by_placeholder(re.compile(r"^Search", re.I)).locator("visible=true")
    try:
        search.first.wait_for(timeout=5000)
        search.first.fill(value)
        anchor = search.first.bounding_box() or anchor
    except PWTimeout:
        pass  # some lists have no search box
    click_option_below(page, value, anchor)
    page.keyboard.press("Escape")
    time.sleep(0.5)


def set_date(page, label, d: date):
    """Set a date filter: try typing dd/mm/yyyy, else use the calendar's month/year selects."""
    dismiss_no_data(page)
    text = d.strftime("%d/%m/%Y")
    box = field(page, label).locator("input").first
    try:
        box.fill(text, timeout=3000)
        box.press("Enter")
        page.keyboard.press("Escape")
        if box.input_value() == text:
            return
    except PWTimeout:
        pass
    field(page, label).click()
    cal = page.locator("div:visible").filter(has=page.locator("select")).filter(has_text="Sun").last
    selects = cal.locator("select")
    selects.nth(0).select_option(label=MONTHS[d.month - 1])
    selects.nth(1).select_option(str(d.year))
    cal.get_by_text(str(d.day), exact=True).first.click()
    page.keyboard.press("Escape")
    time.sleep(0.5)


# ---------- output ----------
def records(obj):
    """Find the first list of dicts in a JSON response."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        return obj
    if isinstance(obj, dict):
        for v in obj.values():
            found = records(v)
            if found:
                return found
    return None


def save(out, stem, ep, hit):
    (out / f"{stem}_{ep}.json").write_text(json.dumps(hit, indent=1, ensure_ascii=False))
    rows = records(hit["response"])
    if rows:
        pd.json_normalize(rows).to_csv(out / f"{stem}_{ep}.csv", index=False)
        return len(rows)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", default="Rajasthan")
    ap.add_argument("--districts", nargs="+", default=["Jaipur"])
    ap.add_argument("--crops", nargs="+", default=list(CROPS), choices=list(CROPS))
    ap.add_argument("--start", default="2015-01-01", help="YYYY-MM-DD")
    ap.add_argument("--end", default="2025-10-30", help="YYYY-MM-DD (the site's latest data so far)")
    ap.add_argument("--calc", default="Monthly", help="Calculation Type as shown on the site")
    ap.add_argument("--out", default=str(ROOT / "data/raw/ceda_api"))
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    ap.add_argument("--pause", type=float, default=3.0, help="seconds between queries")
    a = ap.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
    cap = Capture()
    summary = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not a.headed)
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.on("response", cap.on_response)
        page.goto(URL, wait_until="domcontentloaded", timeout=120000)
        page.get_by_text("Calculation Type", exact=True).wait_for(timeout=60000)
        time.sleep(3)
        dismiss_no_data(page)

        choose(page, "State", a.state)
        # The site opens with start date after end date ("No data"), so fix the dates early.
        set_date(page, "Start Date", start)
        set_date(page, "To Date", end)
        choose(page, "Calculation Type", a.calc)

        for district in a.districts:
            choose(page, "Districts", district)
            for crop in a.crops:
                category, commodity = CROPS[crop]
                stem = f"{district.lower().replace(' ', '_')}_{crop}"
                print(f"[{district} / {crop}] querying ...", flush=True)
                try:
                    choose(page, "Category", category)
                    before = cap.seq
                    choose(page, "Commodity", commodity)
                except PWTimeout as e:
                    print(f"  could not set filters: {e}")
                    summary.append((district, crop, "filter error", 0))
                    continue
                hit = cap.wait_for("quantities", before)
                time.sleep(2)  # let the matching prices response land too
                if dismiss_no_data(page) or hit is None:
                    print("  no data (or timed out)")
                    summary.append((district, crop, "no data", 0))
                else:
                    n = save(out, stem, "quantities", hit)
                    price = cap.latest.get("prices")
                    if price and price["seq"] > before:
                        save(out, stem, "prices", price)
                    print(f"  saved {n} quantity records")
                    summary.append((district, crop, "ok", n))
                time.sleep(a.pause)
        browser.close()

    print("\nSummary")
    for d, c, status, n in summary:
        print(f"  {d:12s} {c:8s} {status:12s} {n}")
    print(f"Files in {out}")


if __name__ == "__main__":
    main()
