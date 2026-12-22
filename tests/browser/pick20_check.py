"""Checks docs/pick-20 in a real browser: every pick is 20 different tries, the squares match the score, and the range matches howsure.py.
Run: python tests/browser/pick20_check.py (needs playwright)"""
import csv, functools, http.server, os, re, sys, threading
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import howsure as h
from playwright.sync_api import sync_playwright
bits = [int(r["success"]) for r in csv.DictReader(open(os.path.join(ROOT, "docs/pick-20/episodes.csv")))]
assert len(bits) == 500 and sum(bits) == 318
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=os.path.join(ROOT, "docs")))
threading.Thread(target=srv.serve_forever, daemon=True).start()
shots = sys.argv[1] if len(sys.argv) > 1 else None
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 1000}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.abort())
    pg.goto(f"http://127.0.0.1:{srv.server_port}/pick-20/", wait_until="domcontentloaded")
    cells = lambda: pg.evaluate("[...document.querySelectorAll('#grid i')].map(c=>c.className)")
    assert len(cells()) == 500 and not any(cells())
    totals = []
    for _ in range(300):
        pg.evaluate("document.getElementById('go').click()"); c = cells(); on = [i for i, x in enumerate(c) if x]
        assert len(on) == 20 and all((c[i] == "w") == bool(bits[i]) for i in on)
        k = sum(bits[i] for i in on); totals.append(k); lo, hi = h.success_range(k, 20)
        assert pg.inner_text("#score") == f"{k} of 20 = {5 * k}%"
        got = re.search(r"range is (\d+)% to (\d+)%", pg.inner_text("#more")); assert abs(int(got[1]) - 100 * lo) <= .51 and abs(int(got[2]) - 100 * hi) <= .51
    assert f"300 picks so far. Lowest {5 * min(totals)}%, highest {5 * max(totals)}%" in pg.inner_text("#sofar")
    assert 12.2 < sum(totals) / 300 < 13.2, sum(totals) / 300
    if shots: pg.reload(wait_until="domcontentloaded"); pg.click("#go"); pg.click("#many"); pg.click("#go"); pg.screenshot(path=shots + "/desk.png")
    pg.click("#all"); c = cells(); assert [x == "w" for x in c] == [bool(x) for x in bits] and "318 of 500" in pg.inner_text("#score")
    pg.set_viewport_size({"width": 375, "height": 800}); assert pg.evaluate("document.documentElement.scrollWidth") <= 375
    if shots: pg.click("#go"); pg.screenshot(path=shots + "/phone.png", full_page=True)
    assert not errs, errs; b.close()
print("pick-20 checks passed")
