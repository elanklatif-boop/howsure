"""Checks for `howsure test` and its any-time stopping rule. Run: python3 test_helper.py"""
import csv, functools, importlib.util, math, os, random, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder that holds howsure.py
H = os.path.join(ROOT, "howsure.py")
spec = importlib.util.spec_from_file_location("hs", H); hs = importlib.util.module_from_spec(spec); spec.loader.exec_module(hs)
from scipy.special import betainc, betaln
checks = 0
def ok(c, m):
    global checks; checks += 1
    if not c: print("FAIL:", m); sys.exit(1)

# ---------- 1. the score is the textbook one (uniform-mixture likelihood ratio), computed independently with scipy ----------
def reference(s, f, t, conf=0.95):
    bar = math.log(1 / (1 - conf)); null = s * math.log(t) + f * math.log(1 - t); area = betaln(s + 1, f + 1)
    below = betainc(s + 1, f + 1, t); above = 1 - below
    if above > 0 and area + math.log(above) - math.log(1 - t) - null >= bar: return "YES"
    if below > 0 and area + math.log(below) - math.log(t) - null >= bar: return "NO"
    return None
rng = random.Random(1)
for _ in range(6000):
    n = rng.randint(1, 250); s = rng.randint(0, n); t = rng.choice([0.5, 0.7, 0.8, 0.9, 0.95, 0.99]); conf = rng.choice([0.9, 0.95, 0.99])
    ok(hs.settled_any_time(s, n - s, t, conf) == reference(s, n - s, t, conf), f"settled_any_time({s},{n - s},{t},{conf}) vs scipy")
ok(hs.settled_any_time(0, 0, 0.9) is None, "no tries -> nothing settled")
ok(next(n for n in range(1, 500) if hs.settled_any_time(n, 0, 0.9) == "YES") == 43, "43 clean tries settle 90%")

# ---------- 1b. long tests (past 1,000 tries) still match scipy; a robot far below its target is never a YES ----------
ok(hs.settled_any_time(700, 300, 0.9, 0.99) == "NO", "700 of 1,000 against a 90% target is a NO")
for _ in range(1500):
    n = rng.randint(1000, 4000); t = rng.choice([0.5, 0.7, 0.8, 0.9, 0.95, 0.99]); conf = rng.choice([0.9, 0.95, 0.99])
    s = rng.randint(0, n) if rng.random() < 0.5 else min(n, max(0, round(n * t + rng.gauss(0, 3) * math.sqrt(n * t * (1 - t)))))
    v = hs.settled_any_time(s, n - s, t, conf)
    ok(v == reference(s, n - s, t, conf), f"settled_any_time({s},{n - s},{t},{conf}) vs scipy")
    ok(not (v == "YES" and s < n * t) and not (v == "NO" and s > (n + 1) * t), f"{s} of {n} against {t} came out {v}")
for t in (0.8, 0.9, 0.95):
    for n in (999, 1000, 1001, 2000):
        for s in range(n // 2, n + 1, 4):
            v = hs.settled_any_time(s, n - s, t, 0.99)
            ok(not (v == "YES" and s < n * t), f"{s} of {n} against {t} came out YES")
            if v: ok(hs.judge(s, n, t) == v, f"any-time says {v} at {s}/{n} target {t} but the fixed test says {hs.judge(s, n, t)}")

# ---------- 2. whenever the any-time rule settles, the ordinary fixed test agrees ----------
for t in (0.5, 0.7, 0.8, 0.9, 0.95, 0.99):
    for n in range(1, 261):
        for s in range(n + 1):
            v = hs.settled_any_time(s, n - s, t)
            if v: ok(hs.judge(s, n, t) == v, f"any-time says {v} at {s}/{n} target {t} but the fixed test says {hs.judge(s, n, t)}")

# ---------- 3. peeking after EVERY try: wrong answers stay at or under 5% ----------
@functools.lru_cache(maxsize=None)
def decide(s, f, t): return hs.settled_any_time(s, f, t)
def first_verdict(p, t, horizon, rng):
    s = f = 0
    for _ in range(horizon):
        if rng.random() < p: s += 1
        else: f += 1
        v = decide(s, f, t)
        if v: return v, s + f
    return None, horizon
rng = random.Random(2026); SIMS, HORIZON = 4000, 400
report = []
for t in (0.8, 0.9):
    yes = no = 0
    for _ in range(SIMS):                      # a robot sitting exactly on the target: both YES and NO would be wrong
        v, _ = first_verdict(t, t, HORIZON, rng); yes += v == "YES"; no += v == "NO"
    ok(yes / SIMS <= 0.05 and no / SIMS <= 0.05, f"target {t}: robot on the target got wrong YES {yes / SIMS:.3f}, wrong NO {no / SIMS:.3f} when checked after every try")
    report.append(f"target {t:.0%}, robot exactly on it, checked after every one of {HORIZON} tries: wrong YES {100 * yes / SIMS:.1f}%, wrong NO {100 * no / SIMS:.1f}%")
    worse = sum(first_verdict(t - 0.05, t, HORIZON, rng)[0] == "YES" for _ in range(SIMS))
    better = sum(first_verdict(min(t + 0.05, 0.999), t, HORIZON, rng)[0] == "NO" for _ in range(SIMS))
    ok(worse / SIMS <= 0.05 and better / SIMS <= 0.05, f"target {t}: wrong YES below target {worse / SIMS:.3f}, wrong NO above target {better / SIMS:.3f}")
# the thing this rule protects against: peeking with the ordinary test is NOT safe
@functools.lru_cache(maxsize=None)
def naive(s, f, t): return hs.judge(s, s + f, t)
bad = 0
for _ in range(SIMS):
    s = f = 0
    for _ in range(HORIZON):
        if rng.random() < 0.9: s += 1
        else: f += 1
        if naive(s, f, 0.9) == "YES": bad += 1; break
ok(bad / SIMS > 0.10, f"peeking with the ordinary test should give far more than 5% wrong YES (got {bad / SIMS:.3f})")
report.append(f"same robot, peeking with the ORDINARY test instead: wrong YES {100 * bad / SIMS:.1f}%  <- why the any-time rule exists")
# and it is useful: a clearly bad robot is caught fast, a clearly good one gets its YES
bad_stops = [first_verdict(0.5, 0.9, HORIZON, rng) for _ in range(2000)]
ok(all(v == "NO" for v, _ in bad_stops), "a 50% robot always ends as NO against a 90% target")
good_stops = [first_verdict(0.99, 0.9, HORIZON, rng) for _ in range(2000)]
ok(sum(v == "YES" for v, _ in good_stops) / 2000 > 0.99, "a 99% robot gets its YES against a 90% target")
report.append(f"50% robot vs 90% target: NO after {sum(n for _, n in bad_stops) / 2000:.1f} tries on average.  99% robot: YES after {sum(n for v, n in good_stops if v) / sum(1 for v, _ in good_stops if v):.0f} tries on average")

# ---------- 4. the helper itself, driven with scripted answers ----------
d = tempfile.mkdtemp()
def run(answers, *args, cwd=d):
    r = subprocess.run([sys.executable, H, *args], input=answers, capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout, r.stderr
def rows(name):
    with open(os.path.join(d, name), newline="") as f: return list(csv.DictReader(f))
c, o, e = run("y\ny\nn\n3\ny\nmaybe\nu\ny\nq\n", "test", "--target", "0.9", "--file", "a.csv")
ok(c == 0 and "New test: 36 tries" in o and "Type y if it worked or n if it failed." in o and "Undone: the try on" in o, f"first session {o[-400:]} {e}")
r = rows("a.csv")
ok(len(r) == 36 and [x["success"] for x in r[:5]] == ["1", "1", "0", "1", ""] and r[2]["reason"] == "dropped", "tries saved, reason 3 = dropped, undo then redo")
ok("Stopped with 32 tries to go" in o and "ship a.csv --target 0.9" in o and not os.path.exists(os.path.join(d, "a.csv.saving")), "quit message, pointer to ship, no spare file left")
ok("Heads up: this plan can no longer end in YES" in o and o.count("Heads up") == 1, "one failure against a zero-failure plan: told once")
c, o, e = run("n\nslipped, then fell\nn\n\nq\n", "test", "--target", "0.9", "--file", "a.csv")
r = rows("a.csv")
ok(c == 0 and "Picking up a.csv: 4 of 36 tries already done." in o and r[4]["reason"] == "slipped then fell" and r[5]["success"] == "0" and r[5]["reason"] == "", "carry on later; own words kept (comma removed); Enter skips the reason")
ok("Heads up" not in o, "no repeat of the heads-up when carrying on")
c, o, e = run("", "test", "--target", "0.9", "--file", "a.csv")
ok(c == 0 and "6 of 36 tries already done" in o and "Stopped with 30 tries to go" in o and rows("a.csv") == r, "nobody at the keyboard: nothing lost, nothing changed")
c, o, e = run("u\nu\nq\n", "test", "--target", "0.9", "--file", "b.csv")
ok(c == 0 and o.count("Nothing to undo yet.") == 2 and "Nothing recorded yet" in o, "undo with nothing done")
# a bad robot: stops early with NO, but not before 10 tries
c, o, e = run("n\n1\n" * 36, "test", "--target", "0.9", "--file", "bad.csv")
r = rows("bad.csv")
ok(c == 0 and sum(x["success"] != "" for x in r) == 10 and "You can stop here." in o and "settled: NO, it is below 90%" in o, f"bad robot stops at 10 tries {o[-300:]}")
ok("26 planned tries were not needed" in o and all(x["reason"] == "missed_grasp" for x in r[:10]), "says how many tries were saved")
c, o, e = run("", "test", "--target", "0.9", "--file", "bad.csv")
ok(c == 0 and "You can stop here." in o and sum(x["success"] != "" for x in rows("bad.csv")) == 10, "running it again does not ask for more")
c, o, e = run("y\n" * 5 + "q\n", "test", "--target", "0.9", "--file", "bad.csv", "--keep-going")
ok(c == 0 and sum(x["success"] != "" for x in rows("bad.csv")) == 15, "--keep-going carries on past the early stop")
# a perfect robot on the standard plan: runs all 36, then the fixed-plan verdict
c, o, e = run("y\n" * 36, "test", "--target", "0.9", "--file", "good.csv")
ok(c == 0 and "All tries done:" in o and "YES. 0 failure(s) in 36 tries is enough to back up 90%." in o and "Heads up" not in o, f"perfect robot {o[-300:]}")
c2, o2, _ = run("", "ship", "good.csv", "--target", "0.9", "--out", "none")
ok(c2 == 0 and "Verdict: YES" in o2 and "36 tries" in o2, "ship reads the finished test and agrees")
c2, o2, _ = run("", "report", "good.csv", "--target", "0.9")
ok(c2 == 0 and "YES. 0 failure(s) in 36" in o2 and "by spot" in o2, "report reads it too")
# a long plan (three failures allowed): a clean run earns an early YES before the plan ends
c, o, e = run("y\n" * 90, "test", "--target", "0.9", "--failures", "3", "--file", "long.csv")
r = rows("long.csv"); done = sum(x["success"] != "" for x in r)
ok(c == 0 and len(r) == 81 and done == 62 and "settled: YES, it clears 90%" in o and "19 planned tries were not needed" in o, f"early YES at 62 of {len(r)}: done {done}")
c2, o2, _ = run("", "ship", "long.csv", "--target", "0.9", "--out", "none")
ok("Verdict: YES" in o2 and "19 planned tries are not filled in yet" in o2, "ship agrees with the early YES")
c, o, e = run("y\n" * 60, "test", "--target", "0.9", "--failures", "1", "--file", "mid.csv")
ok(c == 0 and "All tries done:" in o and "YES. 0 failure(s) in 54 tries" in o and "You can stop here" not in o, "a 54-try plan is too short for an early YES, so it runs to the end")
ok(hs.early_stop_confidence(0.95) == 1 - 0.05 / 5 and abs(hs.early_stop_confidence(0.9) - 0.98) < 1e-12, "early stops use the stricter bar")

# ---------- 5. the helper as a whole (early stop + end-of-plan verdict): wrong answers stay at or under 5% ----------
@functools.lru_cache(maxsize=None)
def early(s, f, t): return hs.settled_any_time(s, f, t, hs.early_stop_confidence(0.95)) if s + f >= hs.MIN_TRIES_TO_SETTLE else None
@functools.lru_cache(maxsize=None)
def final(s, n, t): return hs.judge(s, n, t)
rng = random.Random(5)
for t, fails in [(0.9, 0), (0.9, 2), (0.8, 6), (0.95, 2)]:
    n = -(-hs.tries_needed(t, fails) // 9) * 9; yes = no = 0; SIMS2 = 20000
    for _ in range(SIMS2):
        s = f = 0; v = None
        for i in range(n):
            if rng.random() < t: s += 1
            else: f += 1
            if i + 1 < n:
                v = early(s, f, t)
                if v: break
        v = v or final(s, n, t); yes += v == "YES"; no += v == "NO"
    ok(yes / SIMS2 <= 0.05 and no / SIMS2 <= 0.05, f"whole helper, target {t}, plan {n}: wrong YES {yes / SIMS2:.3f}, wrong NO {no / SIMS2:.3f}")
    report.append(f"whole helper, target {t:.0%}, plan of {n} tries, robot exactly on the target: wrong YES {100 * yes / SIMS2:.1f}%, wrong NO {100 * no / SIMS2:.1f}%")
# two brains, mixed order
c, o, e = run("y\n" * 80, "test", "--target", "0.8", "--brains", "act,smolvla", "--spots", "T1,T2", "--file", "two.csv")
r = rows("two.csv")
ok(c == 0 and {x["brain"] for x in r} == {"act", "smolvla"} and "with act" in o and "with smolvla" in o and "act: " in o and "--brain act" in o, f"two brains {o[-300:]}")
ok(r[0]["brain"] != r[1]["brain"] or r[1]["brain"] != r[2]["brain"] or r[2]["brain"] != r[3]["brain"], "brains are mixed, not one after the other")
# existing plan from `howsure plan` works as the file
run("", "plan", "--target", "0.9", "--spots", "A,B,C", "--out", "p.csv")
c, o, e = run("y\nq\n", "test", "--target", "0.9", "--file", "p.csv")
ok(c == 0 and "Picking up p.csv: 0 of 30" in o and "put the object on" in o and rows("p.csv")[0]["success"] == "1", "a checklist from `plan` can be walked through")
# mistakes
for args, needle in [(["test", "--target", "1.5", "--file", "x.csv"], "--target must be between 0 and 1"), (["test", "--file", "x.csv"], "--target"),
                     (["test", "--target", "0.9", "--spots", "T1,T1", "--file", "x.csv"], "same spot twice"), (["test", "--target", "0.9", "--failures", "-1", "--file", "x.csv"], "can't be negative")]:
    c, o, e = run("", *args); ok(c != 0 and needle in e and "Traceback" not in e and not os.path.exists(os.path.join(d, "x.csv")), f"{args} -> {e[-150:]}")
open(os.path.join(d, "notplan.csv"), "w").write("brain,success\na,1\n")
c, o, e = run("y\n", "test", "--target", "0.9", "--file", "notplan.csv")
ok(c != 0 and "is not a test checklist" in e and open(os.path.join(d, "notplan.csv")).read() == "brain,success\na,1\n", "an ordinary results file is refused and left untouched")
open(os.path.join(d, "badplan.csv"), "w").write("run,brain,spot,success,reason,notes\n1,a,T1,maybe,,\n")
c, o, e = run("y\n", "test", "--target", "0.9", "--file", "badplan.csv")
ok(c != 0 and "success must be 1, 0 or empty" in e, "bad value in a checklist")
for line in report: print(line)
print(f"All {checks} helper checks passed.")
