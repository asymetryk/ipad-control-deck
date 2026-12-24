"""Browser walk-through in demo mode. Needs: pip install playwright. Not an iPad test."""
import os, re, subprocess, sys, tempfile, time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else None
env = dict(os.environ, CONTROL_DECK_HOME=tempfile.mkdtemp())
start = lambda: subprocess.Popen([sys.executable, str(ROOT / "deck"), "start", "--demo"], env=env, stdout=subprocess.DEVNULL)
def snap(pg, n):
    if OUT: pg.screenshot(path=str(OUT / (n + ".png")))
srv = start(); time.sleep(1.5)
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        c = b.new_context(viewport=dict(width=1180, height=820), has_touch=True, device_scale_factor=1)
        pg = c.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if "Content Security" in m.text else None)
        pg.goto("http://localhost:8787/")
        expect(pg.locator("#pair")).to_be_visible(); snap(pg, "pair")
        pg.fill("#code", "WRONGONE"); pg.tap("#pair button")
        expect(pg.locator("#pair-error")).to_contain_text("wrong or has expired")
        code = re.search(r"code: (\S+)", subprocess.check_output([sys.executable, str(ROOT / "deck"), "pair"], env=env, text=True))[1]
        pg.fill("#code", code); pg.tap("#pair button")
        expect(pg.locator(".key")).to_have_count(24); expect(pg.locator(".key.empty")).to_have_count(21)
        expect(pg.locator("#status")).to_have_text("Demo mode"); snap(pg, "deck")
        for n in ("safari", "chatgpt", "edge"):
            pg.tap(f"[data-id={n}]"); expect(pg.locator(f"[data-id={n}]")).to_have_class(re.compile("done"))
        pg.tap("[data-id=claude]"); expect(pg.locator("#note")).to_contain_text("not set up")
        pg.wait_for_function("navigator.serviceWorker.controller !== null")
        srv.terminate(); srv.wait()
        expect(pg.locator("#status")).to_have_text("Mac offline", timeout=12000)
        pg.tap("[data-id=safari]"); expect(pg.locator("#note")).to_contain_text("Nothing was sent"); snap(pg, "offline")
        pg.reload(); expect(pg.locator(".key")).to_have_count(24)
        srv = start()
        expect(pg.locator("#status")).to_have_text("Demo mode", timeout=12000)
        pg.tap("[data-id=edge]"); expect(pg.locator("[data-id=edge]")).to_have_class(re.compile("done"))
        for n, w, h in (("small", 1024, 700), ("portrait", 820, 1180)):
            pg.set_viewport_size(dict(width=w, height=h)); pg.wait_for_timeout(900)
            cut = pg.evaluate("[...document.querySelectorAll('.key')].filter(k=>k.scrollHeight>k.clientHeight||k.scrollWidth>k.clientWidth).map(k=>k.dataset.id)")
            assert not cut, (n, cut); snap(pg, n)
        assert not errs, errs
        b.close()
    print("browser checks passed")
finally:
    srv.terminate()
