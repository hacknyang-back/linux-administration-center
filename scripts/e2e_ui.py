#!/usr/bin/env python3
"""Browser end-to-end check of priority flows on lac-test files (no root needed):
chmod via the permissions explorer, ZIP-AES creation via the compression page. usage: LAC_PASS=... e2e_ui.py OUTDIR"""
import os, sys, stat, zipfile, tempfile, secrets
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path(__file__).resolve().parent))
from screenshots import login, URL

fixture = tempfile.TemporaryDirectory(prefix="lac-test-ui-")
BASE = fixture.name
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
os.makedirs(f"{BASE}/docs"); Path(BASE, "docs", "note.txt").write_text("lac e2e\n")  # fresh lac-test fixture
Path(BASE, "lac-test-file.txt").write_text("lac e2e test\n"); os.chmod(f"{BASE}/lac-test-file.txt", 0o644)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1440, "height": 900})
    errors = []; pg.on("pageerror", lambda e: errors.append(str(e)))
    login(pg, "ko", "light")
    # --- chmod 0640 through the GUI
    pg.goto(f"{URL}/#/permissions?path={BASE}"); pg.wait_for_selector("text=lac-test-file.txt")
    pg.click("tr:has-text('lac-test-file.txt') td:nth-child(2)")
    pg.fill("input[placeholder='0755 / u+x']", "0640")
    pg.click("button:has-text('chmod') >> nth=0")
    pg.wait_for_selector(".modal .cli-panel .cmd", timeout=10000)
    pg.screenshot(path=str(out / "e2e-chmod-preview.png"))
    pg.click(".modal .modal-foot button.primary")
    pg.wait_for_selector(".result-banner", timeout=20000)
    pg.screenshot(path=str(out / "e2e-chmod-result.png"))
    banner = pg.inner_text(".result-banner")
    mode = oct(stat.S_IMODE(os.stat(f"{BASE}/lac-test-file.txt").st_mode))
    print("chmod banner:", banner.splitlines()[0], "| real mode:", mode)
    assert mode == "0o640"
    pg.keyboard.press("Escape")
    # --- ZIP-AES through the GUI
    pg.goto(f"{URL}/#/compression?path={BASE}"); pg.wait_for_selector("text=lac-test-file.txt")
    pg.click("tr:has-text('lac-test-file.txt') td:nth-child(2)")
    pg.click("tr:has-text('docs') td:nth-child(2)", modifiers=["Control"])
    pg.click("button:has-text('ZIP (AES-256)')")
    pw = pg.query_selector_all("input[type=password]")
    password = secrets.token_urlsafe(24)
    pw[0].fill(password); pw[1].fill(password)
    pg.screenshot(path=str(out / "e2e-zip-panel.png"))
    pg.click(".card button.primary:has-text('압축')")
    pg.wait_for_selector(".modal .modal-foot button.primary:not([disabled])", timeout=10000)
    pg.click(".modal .modal-foot button.primary")
    pg.wait_for_selector(".result-banner", timeout=30000)
    pg.screenshot(path=str(out / "e2e-zip-result.png"), full_page=True)
    print("zip banner:", pg.inner_text(".result-banner").splitlines()[0])
    zips = list(Path(BASE).glob("*.zip"))
    assert len(zips) == 1
    for z in zips:
        with zipfile.ZipFile(z) as zf:
            assert {i.compress_type for i in zf.infolist()} == {99}
            print("zip:", z.name, "compress_type:", {i.compress_type for i in zf.infolist()}, "(99 = AES)")
    print("page errors:", errors)
    assert not errors
    b.close()
fixture.cleanup()
