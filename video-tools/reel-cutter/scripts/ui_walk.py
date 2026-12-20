# /// script
# requires-python = ">=3.11,<3.13"   # newer Pythons may have no ready-made packages, and uv then compiles them
# dependencies = ["playwright==1.58.0"]
# ///
"""Walk every screen of the page in a headless browser and fail on any page error or 4xx.

    python3 reel.py serve --port 8799
    uv run scripts/ui_walk.py --base http://127.0.0.1:8799 [--video <id>] [--mobile] [--shots DIR]

`uv run --with playwright==1.58.0 playwright install chromium` once if the browser is missing.
"""

from __future__ import annotations

import argparse
import os
import time

from playwright.sync_api import sync_playwright


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    ap.add_argument("--video", help="a video id to open; defaults to the first card in the library")
    ap.add_argument("--mobile", action="store_true", help="390×844 instead of 1440×900")
    ap.add_argument("--shots", help="directory for screenshots (optional)")
    a = ap.parse_args()
    errors: list[str] = []
    bad: list[str] = []
    vw = {"width": 390, "height": 844} if a.mobile else {"width": 1440, "height": 900}
    if a.shots:
        os.makedirs(a.shots, exist_ok=True)

    def shot(pg, name):
        if a.shots:
            pg.screenshot(path=os.path.join(a.shots, f"{'m' if a.mobile else 'd'}-{name}.png"), full_page=True)

    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_context(viewport=vw).new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" else None)
        pg.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
        pg.goto(a.base + "/#/library")
        pg.wait_for_selector(".vcard, #setup-form", timeout=40000); time.sleep(1.5)
        shot(pg, "library")
        vid = a.video or pg.evaluate("document.querySelector('.vcard')?.dataset.id")
        for route, name, wait in [(f"#/video/{vid}", "video", "#v-analyse"), ("#/inbox", "inbox", "#inbox-list"), ("#/reels", "reels", "#reels-page"), ("#/shoots", "shoots", "#sh-add"),
                                  ("#/insights", "insights", "#ch-spark, .empty"), ("#/explainers", "approvals", "#content .empty, #content .card, #content a"),
                                  ("#/settings?tab=channels", "settings", "#set-panes section"), ("#/settings?tab=brief", "brief", "#set-profile"), ("#/settings?tab=brand", "brand", "#set-panes section"),
                                  ("#/setup", "setup", "#setup-form"), (f"#/reel/{vid}", "review", "#cand-list, #video")]:
            if not vid and name in ("video", "review"):
                continue
            pg.goto(a.base + "/" + route)
            try:
                pg.wait_for_selector(wait, timeout=30000)
            except Exception:
                errors.append(f"{name}: {wait} did not appear")
            time.sleep(1.2)
            shot(pg, name)
        if pg.locator("#btn-activity").count():
            pg.goto(a.base + "/#/library"); pg.wait_for_selector("#btn-activity", timeout=30000); pg.click("#btn-activity"); time.sleep(1); shot(pg, "activity")
        b.close()
    print(f"screens ok · {len(errors)} page error(s) · {len(bad)} response(s) ≥ 400")
    for e in errors + bad:
        print("  ", e)
    return 1 if errors or bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
