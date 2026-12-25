import sys, csv, random, subprocess, tempfile, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder that holds howsure.py
sys.path.insert(0, ROOT)
import howsure as h
from scipy.stats import binom
ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, detail)
HS = os.path.join(ROOT, "howsure.py")
def run(*a):
    p = subprocess.run([sys.executable, HS, *a], capture_output=True, text=True, cwd=tempfile.gettempdir()); return p.returncode, p.stdout + p.stderr

# 1. plan maths for many settings
for target in (0.8, 0.9, 0.95, 0.99):
    for f in (0, 1, 2):
        for spots in (h.SPOT_GROUPS["training"], h.SPOT_GROUPS["all"], ["A", "B"], ["X"]):
            rows, total, per, allowed = h.make_plan(target, f, 0.95, spots, ["a", "b"], 0)
            need = h.tries_needed(target, f, 0.95)
            check("enough", total >= need and total - need < len(spots), (target, f, len(spots), total, need))
            check("even", all(sum(1 for r in rows if r["spot"] == s and r["brain"] == "a") == per for s in spots))
            check("allowed_valid", binom.cdf(allowed, total, 1 - target) <= 0.05 + 1e-12 and allowed >= f)
            check("allowed_max", binom.cdf(allowed + 1, total, 1 - target) > 0.05)
            check("rows", len(rows) == 2 * total and [r["run"] for r in rows] == list(range(1, 2 * total + 1)))
r1 = h.make_plan(0.9, 0, 0.95, h.SPOT_GROUPS["training"], ["x"], 0)[0]
r2 = h.make_plan(0.9, 0, 0.95, h.SPOT_GROUPS["training"], ["x"], 0)[0]
r3 = h.make_plan(0.9, 0, 0.95, h.SPOT_GROUPS["training"], ["x"], 1)[0]
check("same_seed", r1 == r2); check("diff_seed", r1 != r3)
check("shuffled", [r["spot"] for r in r1] != sorted(r["spot"] for r in r1))
rows = h.make_plan(0.9, 0, 0.95, ["A", "B"], ["p", "q"], 0)[0]
check("brains_mixed", [r["brain"] for r in rows] != sorted(r["brain"] for r in rows))

# 2. full loop: plan -> fill -> report
d = tempfile.mkdtemp(); plan = os.path.join(d, "plan.csv")
c, o = run("plan", "--target", "0.9", "--out", plan); check("cli_plan", c == 0 and "36 tries" in o and os.path.exists(plan), o)
def fill(path, fail_spots, how_many=None):
    rows = list(csv.DictReader(open(path)))
    for i, r in enumerate(rows):
        if how_many is not None and i >= how_many: break
        bad = r["spot"] in fail_spots
        r["success"] = "0" if bad else "1"; r["reason"] = "missed_grasp" if bad else ""
    w = csv.DictWriter(open(path, "w", newline=""), fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
fill(plan, set())
c, o = run("report", plan, "--target", "0.9"); check("yes", c == 0 and "YES. 0 failure(s) in 36" in o and "by spot" in o, o)
fill(plan, {"T9"})
c, o = run("report", plan, "--target", "0.9"); check("below_but_not_sure", c == 0 and "NOT YET. 4 failure(s) in 36 tries looks below 90%" in o and "T9" in o and "0 of 4" in o and "NO." not in o, o)
fill(plan, {"T7", "T8", "T9"})
c, o = run("report", plan, "--target", "0.9"); check("no", c == 0 and "NO. 12 failure(s) in 36 tries" in o and "NOT YET" not in o, o)
plan2 = os.path.join(d, "p2.csv"); run("plan", "--target", "0.9", "--out", plan2)
fill(plan2, set(), how_many=20)
c, o = run("report", plan2, "--target", "0.9"); check("not_yet", c == 0 and "NOT YET" in o and "16 planned tries are not filled in yet" in o, o)
# NOT YET never says "N more tries": adding tries until it says YES is not a fair test
check("not_yet_count", "more tries" not in o and "run a new test: 29 tries with no failures" in o and "A plan only gives its verdict once every planned try is run" in o, o)
# one failure early, still ok to claim with enough tries?
c, o = run("report", os.path.join(ROOT, "example_runs.csv"), "--target", "0.6"); check("example_target", c == 0 and "Can you claim at least 60%" in o, o)
c, o = run("report", os.path.join(ROOT, "example_runs.csv")); check("old_report_unchanged", "by spot" not in o and "Can you claim" not in o and "not filled" not in o, o)

# 3. errors
for args in (["plan", "--target", "1.2"], ["plan", "--target", "0.9", "--spots", "T1,T1"], ["plan", "--target", "0.9", "--spots", ","], ["plan"]):
    c, o = run(*args); check("err", c == 2 and "Traceback" not in o, (args, o))
c, o = run("plan", "--target", "0.9", "--spots", "T1,T5,E2", "--out", os.path.join(d, "x.csv")); check("custom_spots", c == 0 and "at each of 3 spots: T1, T5, E2" in o, o)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
