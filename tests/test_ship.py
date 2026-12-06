"""Checks for `howsure ship`. Run: python3 test_ship.py"""
import csv, importlib.util, json, math, os, random, re, subprocess, sys

import tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder that holds howsure.py
HOWSURE = os.path.join(ROOT, "howsure.py")
D = tempfile.mkdtemp()  # test files and pages are written here, not into the repo
spec = importlib.util.spec_from_file_location("howsure", HOWSURE); hs = importlib.util.module_from_spec(spec); spec.loader.exec_module(hs)
from scipy.stats import beta, binom
from statsmodels.stats.proportion import proportion_confint

checks = 0
def ok(cond, msg):
    global checks
    checks += 1
    if not cond:
        print("FAIL:", msg); sys.exit(1)
def close(a, b, tol=1e-9): return abs(a - b) <= tol * max(1.0, abs(a), abs(b))

def run(*args, cwd=D):
    r = subprocess.run([sys.executable, HOWSURE, *args], capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout, r.stderr

def write(name, rows, fields=None):
    path = os.path.join(D, name)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields or list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    return path

def simple(name, successes, tries, brain="robot", **extra):
    return write(name, [{"brain": brain, "success": 1 if i < successes else 0, "reason": "" if i < successes else "missed_grasp", **extra} for i in range(tries)])

# ---------- 1. the two bounds equal the textbook exact (Clopper-Pearson) bounds ----------
for conf in (0.9, 0.95, 0.99):
    a = 1 - conf
    for n in (1, 2, 3, 5, 10, 20, 30, 59, 100, 255, 500):
        for s in sorted({0, 1, 2, n // 3, n // 2, n - 2, n - 1, n} & set(range(n + 1))):
            lo = 0.0 if s == 0 else beta.ppf(a, s, n - s + 1)
            hi = 1.0 if s == n else beta.ppf(1 - a, s + 1, n - s)
            ok(close(hs.at_least(s, n, conf), lo, 1e-9), f"at_least({s},{n},{conf}) vs scipy")
            ok(close(hs.at_most(s, n, conf), hi, 1e-9), f"at_most({s},{n},{conf}) vs scipy")
            sm_lo, sm_hi = proportion_confint(s, n, alpha=2 * a, method="beta")
            ok(close(hs.at_least(s, n, conf), sm_lo, 1e-8) and close(hs.at_most(s, n, conf), sm_hi, 1e-8), f"bounds({s},{n},{conf}) vs statsmodels")
            ok(hs.at_least(s, n, conf) <= s / n <= hs.at_most(s, n, conf), "measured rate sits between the bounds")
for n, s in [(2000, 1850), (5000, 4990), (3000, 1500), (2000, 0), (2000, 2000)]:
    lo = 0.0 if s == 0 else beta.ppf(0.05, s, n - s + 1); hi = 1.0 if s == n else beta.ppf(0.95, s + 1, n - s)
    ok(close(hs.at_least(s, n), lo, 1e-8) and close(hs.at_most(s, n), hi, 1e-8), f"big n bounds ({s},{n})")
for n in (1, 5, 30, 300):   # nothing failed: the classic "rule of three" bound
    ok(close(hs.at_most(0, n), 1 - 0.05 ** (1 / n), 1e-9) and close(hs.at_least(n, n), 0.05 ** (1 / n), 1e-9), f"zero-event bound n={n}")

# ---------- 2. the verdict agrees with the bounds, with `need`, and never contradicts itself ----------
rng = random.Random(3)
for _ in range(4000):
    n = rng.randint(1, 150); s = rng.randint(0, n); conf = rng.choice([0.9, 0.95, 0.99])
    t = rng.choice([0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 0.98, 0.99])
    v = hs.judge(s, n, t, conf)
    lo, hi = hs.at_least(s, n, conf), hs.at_most(s, n, conf)
    if abs(lo - t) > 1e-9 and abs(hi - t) > 1e-9:
        expect = "YES" if lo > t else "NO" if hi < t else "NOT YET"
        ok(v == expect, f"judge({s},{n},{t},{conf})={v} but bounds say {expect} ({lo:.4f},{hi:.4f})")
    ok((v == "YES") == hs.can_claim(n - s, n, t, conf), "YES is exactly can_claim")
    if n - s <= 5: ok((v == "YES") == (n >= hs.tries_needed(t, n - s, conf)), "YES is exactly 'tries >= need'")
    # independent check with scipy's binomial
    yes = binom.cdf(n - s, n, 1 - t) <= 1 - conf; no = binom.cdf(s, n, t) <= 1 - conf
    ok(not (yes and no), "never YES and NO at once")
    ok(v == ("YES" if yes else "NO" if no else "NOT YET"), f"judge vs scipy binom ({s},{n},{t},{conf})")
    if v == "NO": ok(s / n < t, "NO only when measured is below target")
    if v == "YES": ok(s / n > t or s == n, "YES only when measured is above target")
ok(hs.judge(8, 10, 0.9) == "NOT YET" and hs.judge(59, 59, 0.95) == "YES" and hs.judge(58, 58, 0.95) == "NOT YET", "known cases")
ok(hs.judge(13, 30, 0.9) == "NO" and hs.judge(32, 36, 0.9) == "NOT YET" and hs.judge(24, 36, 0.9) == "NO", "known cases 2")

# ---------- 3. "what would settle it": a new planned test, never "keep going until YES" ----------
for _ in range(600):
    n = rng.randint(1, 400); k = rng.randint(0, 6); rate = rng.uniform(0.5, 0.999)
    ok(close(hs.chance_to_pass(n, k, rate), binom.cdf(k, n, 1 - rate), 1e-9), "chance_to_pass vs scipy")
for _ in range(300):
    t = rng.choice([0.7, 0.8, 0.9, 0.95, 0.99]); conf = rng.choice([0.9, 0.95]); k = rng.randint(1, 5)
    start = hs.tries_needed(t, k - 1, conf)
    ok(hs.tries_needed(t, k, conf, start=start) == hs.tries_needed(t, k, conf), "starting the search higher gives the same answer")
    rate = rng.uniform(t + 0.001, 0.9999); plan = hs.easier_plan(t, rate, conf)
    if plan:
        tries, fails = plan
        ok(tries == hs.tries_needed(t, fails, conf) and hs.chance_to_pass(tries, fails, rate) >= 0.8, "the easier plan is a real plan that passes 80% of the time")
        ok(all(hs.chance_to_pass(hs.tries_needed(t, f, conf), f, rate) < 0.8 for f in range(1, fails)), "and no shorter plan with failures does")
    else:
        ok(all(hs.chance_to_pass(hs.tries_needed(t, f, conf), f, rate) < 0.8 for f in range(1, 6)), "no easier plan only when none reaches 80%")
ok(hs.easier_plan(0.9999, 0.99999, 0.95) is None, "huge plans are not searched")
ok(hs.about(0.376) == "about 38%" and hs.about(0.999) == "over 99%" and hs.about(0.001) == "under 1%" and hs.plan_words(1500, 0) == "1,500 tries with no failures" and hs.plan_words(46, 1) == "46 tries with at most 1 failure(s)", "wording")
# the advice the old version gave ("N more tries with no failures") is not safe: following it turns a 5% error into far more
sim = random.Random(11); wrong = 0
for _ in range(1500):
    s_ = sum(sim.random() < 0.9 for _ in range(29)); n_ = 29
    while n_ < 120 and hs.judge(s_, n_, 0.9) == "NOT YET":
        s_ += sim.random() < 0.9; n_ += 1
    wrong += hs.judge(s_, n_, 0.9) == "YES"
ok(wrong / 1500 > 0.08, f"adding tries until YES gives a wrong YES {wrong / 1500:.3f} of the time for a robot exactly on the target")

# ---------- 4. rounding never makes the page contradict the verdict ----------
for _ in range(3000):
    n = rng.randint(1, 400); s = rng.randint(0, n); t = rng.choice([0.5, 0.8, 0.9, 0.95, 0.99, 0.999, 0.9999])
    lo, hi = hs.at_least(s, n), hs.at_most(s, n); v = hs.judge(s, n, t)
    shown_lo = float(hs.pct_floor(lo, t).rstrip("%")); shown_hi = float(hs.pct_ceil(hi, t).rstrip("%"))
    ok(shown_lo <= lo * 100 + 1e-9 and shown_hi >= hi * 100 - 1e-9, "lower bound rounds down, upper bound rounds up")
    if abs(lo - t) < 1e-9 or abs(hi - t) < 1e-9: continue
    if v == "YES": ok(shown_lo >= t * 100 - 1e-9, f"YES but page would show at least {shown_lo}% under target {t} ({s}/{n})")
    else: ok(shown_lo < t * 100, f"{v} but page would show at least {shown_lo}% for target {t} ({s}/{n})")
    if v == "NO": ok(shown_hi <= t * 100 + 1e-9, f"NO but page would show at most {shown_hi}% over target {t}")
    else: ok(shown_hi > t * 100, f"{v} but page would show at most {shown_hi}% for target {t} ({s}/{n})")
ok(hs.pct_floor(0.89961) == "89.9%" and hs.pct_ceil(0.99501) == "99.6%" and hs.pct_floor(1.0) == "100%" and hs.pct_ceil(0.0) == "0%", "rounding direction")

# ---------- 5. the command: three verdicts ----------
p = simple("yes.csv", 59, 59)
c, o, e = run("ship", p, "--target", "0.95", "--out", "yes.html")
ok(c == 0 and "Verdict: YES" in o and "Measured:  59 of 59 = 100%" in o and "Settled." in o, f"YES run {e}")
ok(f"At least:  {hs.pct_floor(hs.at_least(59, 59), 0.95)}" in o and "At most:   100%" in o, "YES bounds printed")
page = open(os.path.join(D, "yes.html")).read()
ok("<b>YES</b>" in page and "&#10003;" in page and "var(--good)" in page and "not a safety certification" in page, "YES page")
p = simple("notyet.csv", 58, 58)
c, o, e = run("ship", p, "--target", "0.95", "--out", "none")
ok(c == 0 and "Verdict: NOT YET" in o and "Fewest tries: a new test of 59 tries with no failures." in o and "Wrote" not in o, f"NOT YET run {o}")
ok("Don't add tries to this test until it says YES" in o and "more tr" not in o and "would pass that" not in o, "NOT YET never says to keep adding tries; no pass chance for a perfect score")
ok("is at least " in o and "(each with 95% confidence)" in o and "anywhere from" not in o, "the two bounds are named as two one-sided bounds, not one range")
ok(not os.path.exists(os.path.join(D, "none")), "--out none writes nothing")
p = simple("below.csv", 8, 10)
c, o, e = run("ship", p, "--target", "0.9", "--out", "below.html")
ok(c == 0 and "Verdict: NOT YET" in o and "Under 20 tries" in o, "8 of 10 at 90% is NOT YET, not NO")
ok("The measured 80% is under the target, so a new test would most likely fail too." in o, "says where the current rate leads")
ok("Fewest tries: a new test of 29 tries with no failures." in o and "would pass that" not in o, "fewest tries printed, with no pass chance for a rate under the target")
c, o, e = run("ship", os.path.join(ROOT, "example_ship.csv"), "--target", "0.9", "--out", "none")
plan = hs.easier_plan(0.9, 58 / 60, 0.95)
ok(f"A robot truly at the measured 96.7% would pass that {hs.about(0.9 ** 0 * (58 / 60) ** 29)} of the time." in o, "pass chance of the shortest plan")
ok(plan == (89, 4) and f"For a better chance, allow failures: {hs.plan_words(*plan)} would pass {hs.about(hs.chance_to_pass(*plan, 58 / 60))} of the time at that rate." in o, f"the easier plan is printed {o}")
page = open(os.path.join(D, "below.html")).read()
ok("<b>NOT YET</b>" in page and "var(--warning)" in page and "#0b0b0b" in page, "NOT YET page uses dark ink on the yellow mark")
p = simple("no.csv", 13, 30)
c, o, e = run("ship", p, "--target", "0.9", "--out", "no.html")
ok(c == 0 and "Verdict: NO" in o and "Verdict: NOT YET" not in o and f"at most {hs.pct_ceil(hs.at_most(13, 30), 0.9)}" in o, "NO run")
ok(f"The highest target this data could back up today is {hs.pct_floor(hs.at_least(13, 30))}." in o, "NO says what it could back up")
ok("<b>NO</b>" in open(os.path.join(D, "no.html")).read(), "NO page")
p = simple("exact.csv", 9, 10)
c, o, e = run("ship", p, "--target", "0.9", "--out", "none")
ok(c == 0 and "Verdict: NOT YET" in o and "sits exactly on the target" in o, "rate exactly on target")
c, o, e = run("--confidence", "0.9", "ship", simple("c90.csv", 22, 22), "--target", "0.9", "--out", "none")
ok(c == 0 and "Verdict: YES" in o and "90% confidence" in o, "22 clean tries back up 90% at 90% confidence")
c, o, e = run("ship", os.path.join(D, "c90.csv"), "--target", "0.9", "--out", "none")
ok(c == 0 and "Verdict: NOT YET" in o, "but not at 95% confidence")
# the terminal and report --target agree on the same file
for name, n_s, n_t, t in [("yes.csv", 59, 59, "0.95"), ("no.csv", 13, 30, "0.9"), ("below.csv", 8, 10, "0.9")]:
    _, ship_out, _ = run("ship", os.path.join(D, name), "--target", t, "--out", "none")
    _, rep_out, _ = run("report", os.path.join(D, name), "--target", t)
    v = re.search(r"Verdict: (YES|NOT YET|NO)", ship_out).group(1)
    ok(f"robot  {v}." in rep_out, f"report --target and ship agree on {name}: {v}")

# ---------- 6. rare failures ----------
rows = [{"brain": "act", "success": 1, "reason": "", "collision": 0} for _ in range(100)]
rows[3].update(success=0, reason="collision", collision=1)
rows[7].update(success=0, reason="missed_grasp", collision=1)   # missed first, then hit something: reason alone would miss this
rows[9].update(collision="2")                                    # succeeded but bumped twice on the way
p = write("rare.csv", rows)
c, o, e = run("ship", p, "--target", "0.9", "--out", "rare.html")
ok(c == 0 and f"collision: 3 of 100 tries = 3%   could be as high as {hs.pct_ceil(hs.at_most(3, 100))}" in o, f"column is the true count {o}")
ok("limit" not in o.split("3. Rare failures")[1].split("4.")[0] and "undercount" not in o, "no limit asked, column used so no undercount warning")
ok(close(hs.at_most(3, 100), beta.ppf(0.95, 4, 97), 1e-9), "rare upper bound vs scipy")
c, o, e = run("ship", p, "--target", "0.9", "--rare", "collision=0.1", "--out", "none")
ok(c == 0 and "limit 10%: YES" in o and "Verdict: YES" in o and "Every rare-failure limit is met too." in o, "limit met")
ok("collision limit: settled as YES." in o, "settle section names the met limit")
c, o, e = run("ship", p, "--target", "0.9", "--rare", "collision=0.05", "--out", "none")
need = hs.tries_needed(0.95, 0, 0.95)
ok(c == 0 and "limit 5%: NOT YET" in o and f"A new test of {need} tries with no collision would back up this limit." in o, "limit not yet")
c2, o2, e2 = run("ship", p, "--target", "0.9", "--rare", "collision=5%", "--out", "none")
ok(c2 == 0 and o2 == o, "a limit can be written as a percent")
c2, o2, e2 = run("ship", p, "--target", "0.9", "--rare", "collision=five", "--out", "none")
ok(c2 != 0 and "collision=0.02 or collision=2%" in e2, "a limit that is not a number says both ways to write it")
ok("Verdict: NOT YET" in o and "not enough tries yet to back up the limit on: collision" in o, "success YES + limit NOT YET -> NOT YET overall")
ok("Success target: Settled." in o and f"collision limit: A new test of {need} tries with no collision would back up this limit." in o, "settle section says which line is about what")
rows2 = [dict(r) for r in rows]
for i in range(20, 35): rows2[i]["collision"] = 1
p2 = write("rare_bad.csv", rows2)
c, o, e = run("ship", p2, "--target", "0.9", "--rare", "collision=0.05", "--out", "none")
ok(c == 0 and "limit 5%: NO" in o and "Verdict: NO" in o and "over the 5% limit even in the lucky case" in o, "success YES + limit NO -> NO overall")
ok(hs.judge(100 - 18, 100, 0.95) == "NO" and binom.sf(17, 100, 0.05) <= 0.05, "that NO is right by scipy")
ok("collision limit: settled as NO. It happens too often for a 5% limit." in o, "settle section names the failed limit")
# without the column: counted from the reason, with a warning
rows3 = [{k: v for k, v in r.items() if k != "collision"} for r in rows]
p3 = write("rare_reason.csv", rows3)
c, o, e = run("ship", p3, "--target", "0.9", "--out", "none")
ok(c == 0 and "collision: 1 of 100 tries = 1%" in o and "It can undercount" in o, "reason fallback warns it can undercount")
# blank cells are 'not recorded', not 'no'
rows4 = [dict(r) for r in rows]
for i in range(50, 60): rows4[i]["collision"] = ""
c, o, e = run("ship", write("rare_blank.csv", rows4), "--target", "0.9", "--out", "none")
ok(c == 0 and "collision: 3 of 90 tries" in o and "10 tries have no value in the collision column" in o, "blanks left out of the count")
c, o, e = run("ship", p, "--target", "0.9", "--rare", "collision=0.1", "--rare", "missed_grasp", "--out", "none")
ok(c == 0 and "missed_grasp: 1 of 100 tries = 1%" in o and "limit 10%: YES" in o, "two rare failures, one from the reason")
c, o, e = run("ship", simple("norare.csv", 30, 30), "--target", "0.9", "--out", "none")
ok(c == 0 and f"collision: 0 of 30 tries = 0%   could be as high as {hs.pct_ceil(1 - 0.05 ** (1 / 30))}" in o, "zero collisions still gets an honest upper bound")

# ---------- 7. brains, spots, blanks, lerobot folders ----------
rows = [{"brain": b, "spot": f"T{i % 3 + 1}", "success": 1 if (b == "good" or i % 3) else 0, "reason": "" if (b == "good" or i % 3) else "dropped"} for b in ("good", "weak") for i in range(30)]
rows += [{"brain": "good", "spot": "T1", "success": "", "reason": ""}] * 4
p = write("two.csv", rows)
c, o, e = run("ship", p, "--target", "0.9", "--out", "none")
ok(c != 0 and "has 2 brains (good, weak)" in e and "--brain NAME" in e and "Traceback" not in e, "two brains need --brain")
c, o, e = run("ship", p, "--target", "0.9", "--brain", "good", "--out", "none")
ok(c == 0 and "(good, 30 tries" in o and "Weakest spots" not in o and "4 planned tries are not filled in yet" in o, f"--brain good {o}")
ok(hs.judge(30, 30, 0.9) == "YES" and "Verdict: NOT YET" in o and "Stopped at 30 of 34 planned tries, before the plan was finished" in o and "Finish the plan: 4 of 34 planned tries are still to run." in o,
   f"a plan stopped part-way gets no YES from the ordinary test {o}")
rows_done = rows[:60] + [{"brain": "good", "spot": "T1", "success": 1, "reason": ""}] * 4
c, o, e = run("ship", write("two_done.csv", rows_done), "--target", "0.9", "--brain", "good", "--out", "none")
ok(c == 0 and "Verdict: YES" in o and "(good, 34 tries" in o and "planned tries" not in o, "the same plan, finished, gets its YES")
c, o, e = run("ship", p, "--target", "0.9", "--brain", "weak", "--out", "none")
ok(c == 0 and "planned tries" not in o and "Stopped at" not in o, "blank tries of another brain do not count against this one")
long_plan = [{"brain": "r", "spot": "T1", "success": 1, "reason": ""}] * 70 + [{"brain": "r", "spot": "T1", "success": "", "reason": ""}] * 5
c, o, e = run("ship", write("early.csv", long_plan), "--target", "0.9", "--out", "early.html")
ok(hs.settled_any_time(70, 0, 0.9, hs.early_stop_confidence(0.95)) == "YES" and "Verdict: YES" in o and "Stopped at 70 of 75 planned tries, because the stopping rule" in o and "Settled early" in o, f"an early stop the any-time rule allows keeps its YES {o}")
ok("70 of 75 planned tries run" in open(os.path.join(D, "early.html")).read(), "the page says how much of the plan was run")
c, o, e = run("ship", p, "--target", "0.9", "--brain", "weak", "--out", "weak.html")
ok(c == 0 and "Verdict: NO" in o and "Weakest spots  (3 spots tested)" in o and "T1         0 of 10 = 0%" in o, "--brain weak")
ok("The other 2 spots succeeded every time." in o and "dropped" in o and "10 of 30 tries" in o, "spot note and reasons")
c, o, e = run("ship", p, "--target", "0.9", "--brain", "nope", "--out", "none")
ok(c != 0 and "no brain called 'nope'" in e and "good, weak" in e, "unknown brain")
lr_dir = os.path.join(ROOT, "example_lerobot", "checkpoint_new")
c, o, e = run("ship", lr_dir, "--target", "0.7", "--out", "lr.html")
ok(c == 0 and "(checkpoint_new, 90 tries" in o and "68 of 90 = 75.6%" in o and "Rare failures" not in o and "Why it failed" not in o, f"lerobot folder {o} {e}")
ok("Weakest tasks  (3 tasks tested)" in o and "tabletop_1 17 of 30 = 56.7%" in o and "Few tries per task" in o, "a lerobot run lists its weakest tasks")
ok("Weakest tasks (3 tested)" in open(os.path.join(D, "lr.html")).read(), "and so does its page")
ok(re.search(r"Verdict: (YES|NOT YET|NO)", o).group(1) == hs.judge(68, 90, 0.7), "lerobot verdict")
c, o, e = run("ship", lr_dir, "--target", "0.7", "--rare", "collision", "--out", "none")
ok(c != 0 and "no collision column and no failure reasons" in e, "can't count collisions from a lerobot folder")

# ---------- 8. the page ----------
nasty = '<script>alert(1)</script> & "quotes"'
rows = [{"brain": nasty, "spot": "<b>T1</b>", "success": 0, "reason": "<img src=x onerror=alert(2)>"}] * 3 + [{"brain": nasty, "spot": "T2", "success": 1, "reason": ""}] * 9
c, o, e = run("ship", write("nasty.csv", rows), "--target", "0.9", "--conditions", "<i>lab</i> & bench", "--target-from", "<u>buyer</u> & co", "--out", "nasty.html")
page = open(os.path.join(D, "nasty.html")).read()
ok(c == 0 and "<script>" not in page.replace("<script>alert", "X") and "<script>alert(1)" not in page and "<img" not in page and "<i>lab" not in page, "everything from the file is escaped")
ok("&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;quotes&quot;" in page and "&lt;i&gt;lab&lt;/i&gt; &amp; bench" in page, "escaped text is shown")
ok("Target set by: &lt;u&gt;buyer&lt;/u&gt; &amp; co" in page and "<u>buyer" not in page and "Set by:  <u>buyer</u> & co" in o, "who set the target is shown, escaped on the page")
ok("<script" not in page and "http://" not in page and "https://" not in page, "page has no scripts and loads nothing from the internet")
for name in ("yes.html", "below.html", "no.html", "rare.html", "weak.html", "lr.html", "nasty.html"):
    page = open(os.path.join(D, name)).read()
    ok(page.startswith("<!DOCTYPE html>") and page.count("<b>YES</b>") + page.count("<b>NOT YET</b>") + page.count("<b>NO</b>") == 1, f"{name}: one verdict")
    ok("Conditions:" in page and page.count("Target set by:") == 1 and page.count("Tested under these conditions only") == 1 and "<svg" in page and 'role="img"' in page, f"{name}: fixed parts present")
    nums = [float(v) for v in re.findall(r'(?:x|x1|x2|cx|width)="(-?[0-9.]+)"', page.split("<svg")[1].split("</svg>")[0])]
    ok(all(0 <= v <= 600 for v in nums), f"{name}: picture stays inside its frame")
_, term, _ = run("ship", os.path.join(D, "rare.csv"), "--target", "0.9", "--rare", "collision=0.05", "--out", "same.html")
page = open(os.path.join(D, "same.html")).read()
v = re.search(r"Verdict: (YES|NOT YET|NO)", term).group(1)
ok(f"<b>{v}</b>" in page, "page and terminal give the same verdict")
for label in ("At least:", "At most:"):
    value = re.search(label + r"\s+([0-9.]+%)", term).group(1)
    ok(f"<strong>{value}</strong>" in page, f"page and terminal show the same '{label}' number")
ok("Conditions: not recorded" in open(os.path.join(D, "yes.html")).read(), "no --conditions -> says not recorded")
ok("Not recorded: the test conditions and who set the target. Without them, a reader can't tell" in open(os.path.join(D, "yes.html")).read() and "every try had the same chance of success" in open(os.path.join(D, "yes.html")).read(), "the page says what is missing, and what it assumes")
ok("Target set by: not recorded" in open(os.path.join(D, "yes.html")).read() and "Set by:  not recorded (add --target-from" in term, "no --target-from -> says not recorded, and the terminal says how to add it")
_, term2, _ = run("ship", os.path.join(D, "rare.csv"), "--target", "0.9", "--rare", "collision=0.05", "--target-from", "customer spec v2", "--out", "same2.html")
ok(term2.replace("Set by:  customer spec v2", "X") == term.replace(term.split("Set by:  ")[1].split("\n")[0], "").replace("Set by:  ", "X").replace("same.html", "same2.html"), "--target-from changes only its own line, never the verdict")
page2 = open(os.path.join(D, "same2.html")).read()
ok("Not recorded: the test conditions. Without it, a reader" in page2 and "Not recorded: the test conditions and who set the target. Without them, a reader" in page, "the page names exactly what was left out")
strip = lambda text: re.sub(r'<p class="note">Not recorded:.*?</p>\n', "", text).split("Made ")[0]
ok(strip(page2).replace("Target set by: customer spec v2", "X") == strip(page).replace("Target set by: not recorded", "X"), "and only its own lines on the page")
c, o, e = run("ship", os.path.join(D, "rare.csv"), "--target", "0.9", "--conditions", "bench", "--target-from", "spec", "--out", "full.html")
ok("Not recorded" not in open(os.path.join(D, "full.html")).read(), "nothing missing, no note")

# ---------- 9. mistakes get a short message ----------
for args, needle in [
    (["ship", "missing.csv", "--target", "0.9"], "No such file"),
    (["ship", os.path.join(D, "yes.csv"), "--target", "1.2"], "--target must be between 0 and 1"),
    (["ship", os.path.join(D, "yes.csv"), "--target", "0.9", "--rare", "collision=5"], "limit must be between 0 and 1"),
    (["ship", os.path.join(D, "yes.csv"), "--target", "0.9", "--rare", "collision=abc"], "is not a number"),
    (["ship", os.path.join(D, "yes.csv"), "--target", "0.9", "--rare", "collision", "--rare", "collision=0.1"], "same name twice"),
    (["ship", os.path.join(D, "yes.csv"), "--target", "0.9", "--rare", "=0.1"], "needs a name"),
]:
    c, o, e = run(*args, "--out", "none")
    ok(c != 0 and needle in e and "Traceback" not in e, f"{args[1:]} -> {e[-160:]}")
c, o, e = run("ship", os.path.join(D, "yes.csv"), "--out", "none")
ok(c != 0 and "--target" in e, "target is required")
c, o, e = run("ship", write("badcell.csv", [{"brain": "a", "success": 1, "reason": "", "collision": "maybe"}]), "--target", "0.9", "--out", "none")
ok(c != 0 and "line 2: 'maybe' in column collision" in e and "Traceback" not in e, "bad event cell")
c, o, e = run("ship", write("emptycol.csv", [{"brain": "a", "success": 1, "reason": "", "collision": ""}] * 3), "--target", "0.9", "--out", "none")
ok(c != 0 and "collision column is empty" in e, "empty event column")
c, o, e = run("ship", write("noreason.csv", [{"brain": "a", "success": 1}] * 40), "--target", "0.9", "--out", "none")
ok(c == 0 and "Verdict: YES" in o and "Add a column called collision" in o, "no reasons and no column: says how to add one")
c, o, e = run("ship", write("noreason_fail.csv", [{"brain": "a", "success": 1 if i % 4 else 0} for i in range(40)]), "--target", "0.9", "--out", "none")
ok(c == 0 and "Why it failed" not in o and "no reason given" not in o, "failures with no reasons written down: no empty breakdown")
c, o, e = run("ship", write("somereason.csv", [{"brain": "a", "success": 0, "reason": "dropped" if i < 2 else ""} for i in range(5)] + [{"brain": "a", "success": 1, "reason": ""}] * 30), "--target", "0.9", "--out", "none")
ok(c == 0 and "(no reason given)       3 of 35 tries" in o and "dropped" in o, "some reasons missing: the gap is shown, not hidden")

# ---------- 10. does YES mean what it says? simulate robots that are NOT good enough ----------
rng = random.Random(77); wrong_yes = wrong_no = 0; SIMS = 20000
for _ in range(SIMS):
    n = rng.choice([30, 60, 100])
    s = sum(rng.random() < 0.9 for _ in range(n))      # a robot sitting exactly on a 90% target
    v = hs.judge(s, n, 0.9)
    wrong_yes += v == "YES"; wrong_no += v == "NO"
ok(wrong_yes / SIMS <= 0.05 and wrong_no / SIMS <= 0.05, f"a robot exactly at target gets a wrong YES {wrong_yes / SIMS:.3f} / wrong NO {wrong_no / SIMS:.3f} of the time (must each be at most 5%)")
print(f"robot exactly on the target: wrong YES {100 * wrong_yes / SIMS:.1f}%, wrong NO {100 * wrong_no / SIMS:.1f}% (each must be at most 5%)")
print(f"All {checks} ship checks passed.")
