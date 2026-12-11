#!/usr/bin/env python3
"""Take screenshots of LAC pages with Playwright (light/dark, ko/en, narrow) and report JS errors.

usage: LAC_URL=http://127.0.0.1:8000 LAC_USER=admin LAC_PASS=... .venv/bin/python scripts/screenshots.py OUTDIR [page ...]
"""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = os.environ.get("LAC_URL", "http://127.0.0.1:8000")
USER = os.environ.get("LAC_USER", "admin")
PASS = os.environ["LAC_PASS"]
PAGES = ["dashboard", "servers", "users", "groups", "permissions", "network", "firewall", "processes", "services", "logs", "packages",
         "scheduler", "storage", "encryption", "compression", "backup", "integrity", "guide", "audit", "terminal", "settings"]


def login(page, lang, theme):
    page.goto(URL + "/")
    page.evaluate(f"localStorage.setItem('lac.lang','{lang}'); localStorage.setItem('lac.theme','{theme}')")
    page.goto(URL + "/")
    page.wait_for_selector("form, .app", timeout=10000)
    if page.query_selector("form"):
        inputs = page.query_selector_all("form input")
        inputs[0].fill(USER)
        inputs[1].fill(PASS)
        if len(inputs) > 2:
            inputs[2].fill(PASS)
        page.click("form button[type=submit]")
        page.wait_for_selector(".app", timeout=10000)


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    pages = sys.argv[2:] or PAGES
    variants = [("ko", "light", 1440, 900), ("en", "dark", 1440, 900)]
    if os.environ.get("NARROW"):
        variants.append(("ko", "light", 390, 844))
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        for lang, theme, w, hgt in variants:
            ctx = b.new_context(viewport={"width": w, "height": hgt}, locale="ko-KR" if lang == "ko" else "en-US")
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"{lang}/{theme}: {e}"))
            page.on("console", lambda m: m.type == "error" and errors.append(f"console {m.text}"))
            login(page, lang, theme)
            for name in pages:
                page.goto(f"{URL}/#/{name}")
                page.wait_for_timeout(int(os.environ.get("WAIT", "1800")))
                page.screenshot(path=str(out / f"{name}-{lang}-{theme}-{w}.png"), full_page=bool(os.environ.get("FULL")))
            ctx.close()
        b.close()
    for e in errors:
        print("ERROR", e)
    print(f"{len(errors)} errors; screenshots in {out}")
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
