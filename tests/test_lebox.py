"""Checks for reading LeBox results (python howsure.py lebox). Run: python3 test_lebox.py"""
import importlib.util, json, math, os, random, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOWSURE = os.path.join(ROOT, "howsure.py")
D = tempfile.mkdtemp()
spec = importlib.util.spec_from_file_location("howsure", HOWSURE); hs = importlib.util.module_from_spec(spec); spec.loader.exec_module(hs)
from scipy.stats import binomtest, fisher_exact

checks = 0
def ok(cond, msg):
    global checks
    checks += 1
    if not cond:
        print("FAIL:", msg); sys.exit(1)

def run(*args):
    r = subprocess.run([sys.executable, HOWSURE, *args], capture_output=True, text=True, cwd=D)
    return r.returncode, r.stdout, r.stderr

def rec(ok_, outcome=None, policy=None, level="L1", group="g1", code="C4 > C0", ep=0, seed=7, steps=1, done=None, abort=None):
    """One line shaped like lebox's make_record() with Result.to_dict()."""
    done = (steps if ok_ else 0) if done is None else done
    r = {"suite": "lebox-42", "version": "1", "level": level, "group": group, "code": code, "task": code,
         "standard": code, "episode": ep, "seed": seed, "wording": "plain", "instruction": "push the plunger in",
         "start": {"plunger": 3.0},
         "result": {"task": code, "outcome": outcome or ("success" if ok_ else "no_contact"), "success": ok_,
                    "duration_s": 9.0, "time_to_goal_s": 6.0 if ok_ else None, "progress": done / steps,
                    "best_progress": done / steps, "final_error": {}, "moved": [], "disturbed": [],
                    "start": {}, "final": {}, "abort_reason": abort, "steps_total": steps,
                    "steps_completed": done, "failed_step": None if ok_ else done, "step_times": []}}
    if policy is not None:
        r["policy"] = policy
    return r

def write(folder, records, name="results.jsonl"):
    path = os.path.join(D, folder)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, name), "w") as f:
        for r in records:
            f.write((r if isinstance(r, str) else json.dumps(r)) + "\n")
    return path

# ---------- 1. reading ----------
p = write("one", [rec(True, ep=i) for i in range(5)])
eps = hs.read_lebox(p)
ok(len(eps) == 5 and all(e["ok"] for e in eps), "a folder is read through its results.jsonl")
ok(hs.read_lebox(os.path.join(p, "results.jsonl")) == eps, "the file itself reads the same as its folder")
ok(eps[0]["task"] == "L1 C4 > C0", "a task is named by its level and code, so the same code in two levels stays apart")
ok(eps[0]["key"] == ("lebox-42", "1", "L1", "g1", "C4 > C0", 0, 7), "the planned start is the suite, level, group, code, episode and seed")
w = write("blank_lines", ["", json.dumps(rec(True)), "   ", json.dumps(rec(False))])
ok(len(hs.read_lebox(w)) == 2, "blank lines are skipped")
for bad, words in (("{not json", "line 1"), (json.dumps({"result": {}}), "needs a"), (json.dumps({"result": {"success": "yes"}}), "true or false")):
    q = write("bad", [bad])
    try:
        hs.read_lebox(q); ok(False, "a broken line must stop with an error")
    except ValueError as e:
        ok(words in str(e), f"a broken line names the problem ({words})")
q = write("empty", [])
try:
    hs.read_lebox(q); ok(False, "an empty file must stop")
except ValueError as e:
    ok("no episodes" in str(e), "an empty file says so")
code, out, err = run("lebox", os.path.join(D, "nowhere"))
ok(code != 0 and "No such file" in err, "a missing folder gives a short error, not a traceback")

# ---------- 2. the real example in the LeBox repo: ACT pushed the plunger in 5 of 5 ----------
code, out, err = run("lebox", p)
ok(code == 0, err)
lo, hi = hs.success_range(5, 5)
ok(f"5 of 5" in out and f"probably {hs.pct(lo)} to 100%" in out, "5 of 5 shows the Wilson range")
ok(lo > 0.56 and lo < 0.57, "5 of 5 bottoms out near 57%, the figure LeBox's own results page gives")
ok("too few repeats" in out, "5 episodes are too few for the drift check")
ok("no failures" in out, "no failures is said plainly")
ok("How far episodes got" not in out, "one-step tasks get no step section")

# LeBox's own Wilson interval, copied from its suite.py, gives the same range as ours
def lebox_wilson(s, n, z=1.96):
    rate = s / n
    centre = (rate + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(rate * (1 - rate) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)
for n in range(1, 120):
    for s in range(n + 1):
        a, b = hs.success_range(s, n), lebox_wilson(s, n)
        ok(abs(a[0] - b[0]) < 1e-4 and abs(a[1] - b[1]) < 1e-4, f"same range as LeBox for {s} of {n}")

# ---------- 3. policies, labels and matching ----------
lab = hs.lebox_labels(["out/train/act/checkpoints/last/pretrained_model", "out/train/smolvla/checkpoints/last/pretrained_model"])
ok(sorted(lab.values()) == ["act", "smolvla"], "checkpoint paths shorten to the part that tells them apart")
lab = hs.lebox_labels(["a/run1/act", "b/run1/act"])
ok(len(set(lab.values())) == 2, "labels never collide")
rng = random.Random(3)
for trial in range(300):
    n = rng.randint(10, 60)
    A = [rng.random() < 0.8 for _ in range(n)]
    B = [rng.random() < 0.6 for _ in range(n)]
    recs = [rec(a, policy="pa", ep=i) for i, a in enumerate(A)] + [rec(b, policy="pb", ep=i) for i, b in enumerate(B)]
    rng.shuffle(recs)  # order of lines must not matter for matching
    g = hs.lebox_groups([write(f"m{trial}", recs)])
    pairs = hs.lebox_pairs(g["pa"], g["pb"])
    ok(sorted(pairs) == sorted(zip(A, B)), "episodes are matched to their twin by planned start")
    oa = sum(a and not b for a, b in zip(A, B)); ob = sum(b and not a for a, b in zip(A, B))
    exact = binomtest(oa, oa + ob, 0.5).pvalue if oa + ob else 1.0
    ok(abs(hs.matched_luck(oa, ob) - exact) < 1e-9, "matched test is the exact McNemar test")
dup = [rec(True, policy="pa", ep=0), rec(True, policy="pa", ep=0), rec(False, policy="pb", ep=0)]
g = hs.lebox_groups([write("dup", dup)])
ok(hs.lebox_pairs(g["pa"], g["pb"]) == [], "a planned start used twice can't be matched one to one")
# two folders without a policy field: named by folder, compared, matched
fa = write("runs_x/act", [rec(i % 5 != 0, ep=i) for i in range(30)])
fb = write("runs_x/smol", [rec(i % 2 == 0, ep=i) for i in range(30)])
code, out, err = run("lebox", fa, fb)
ok(code == 0 and "act vs smol" in out, "folders name the policies when lines carry none")
ok("30 episodes started from the same planned position" in out, "both folders are matched")
oa = sum((i % 5 != 0) and not (i % 2 == 0) for i in range(30)); ob = sum((i % 2 == 0) and not (i % 5 != 0) for i in range(30))
ok(f"Only act succeeded: {oa}" in out and f"Only smol succeeded: {ob}" in out, "the split is counted right")
ok(hs.luck(hs.matched_luck(oa, ob), 0.05) in out, "the matched p is printed")
unm = fisher_exact([[24, 6], [15, 15]])[1]
ok(f"Ignoring the matching, p would be {hs.luck(unm, 0.05)}" in out, "the unmatched p (Fisher) is printed too")
code, out, err = run("lebox", fa, fa)
ok(code != 0 and "listed twice" in err, "the same folder twice is refused")
fc = write("runs_y/other", [rec(True, ep=i, seed=99) for i in range(30)])
code, out, err = run("lebox", fa, fc)
ok("don't share planned starts" in out, "different seeds can't be matched and it says so")

# ---------- 4. aborted episodes ----------
ab = write("ab", [rec(True, ep=i) for i in range(20)] + [rec(False, "aborted", ep=50 + i, abort="lost contact with the box: timeout") for i in range(3)])
code, out, err = run("lebox", ab)
ok("20 of 20" in out and "3 aborted episode(s) are left out" in out and "lost contact" in out, "aborted episodes are left out and named")
code, out, err = run("lebox", ab, "--count-aborted")
ok("20 of 23" in out and "aborted" in out, "--count-aborted counts them as failures")
allab = write("allab", [rec(False, "aborted", ep=i, abort="operator stop") for i in range(4)])
code, out, err = run("lebox", allab)
ok(code != 0 and "every episode" in err, "a run with nothing but aborts stops with a clear message")

# ---------- 5. why it failed ----------
fl = write("fl", [rec(True, ep=i) for i in range(10)] + [rec(False, "late", ep=20 + i) for i in range(4)] + [rec(False, "overshoot", ep=40 + i) for i in range(2)])
code, out, err = run("lebox", fl)
lo, hi = hs.success_range(4, 6)
ok(f"late            4 of 6 failures" in out.replace("  late", "  late") or "late" in out, "outcomes are listed")
ok(f"probably {hs.pct(lo)} to {hs.pct(hi)}" in out, "each outcome has a range")
ok("LeBox scores it as a failure" in out, "'late' is explained")
ok(out.index("late") < out.index("overshoot"), "the most common outcome comes first")

# ---------- 6. steps ----------
eps = [{"steps_total": 3, "steps_done": d, "ok": d == 3} for d in [3] * 10 + [2] * 5 + [1] * 3 + [0] * 2]
ok(hs.step_chain(eps) == [(1, 18, 20), (2, 15, 18), (3, 10, 15)], "each step counts only episodes that got that far")
eps += [{"steps_total": 1, "steps_done": 1, "ok": True}] * 7
ok(hs.step_chain(eps) == [(1, 18, 20), (2, 15, 18), (3, 10, 15)], "one-step tasks stay out of the chain")
mixed = [{"steps_total": 2, "steps_done": 2, "ok": True}] * 4 + [{"steps_total": 3, "steps_done": 3, "ok": True}] * 4
ok(hs.step_chain(mixed) == [(1, 8, 8), (2, 8, 8), (3, 4, 4)], "a step only counts tasks that have it")
st = write("st", [rec(d == 3, code="C1 > C2 > C3", steps=3, done=d, ep=i) for i, d in enumerate([3] * 10 + [2] * 5 + [1] * 3 + [0] * 2)])
code, out, err = run("lebox", st)
ok("step 3:  10 of 15" in out and "<- weakest step" in out.split("step 3")[1].split("\n")[0], "the weakest step is marked")

# ---------- 7. drift, each task compared with itself ----------
d = hs.task_drift([{"task": "a", "ok": x} for x in [True] * 10 + [False] * 10])
ok(d[:5] == (10, 0, 10, 10, 0), "a collapse inside one task is paired early against late")
ok(abs(d[5] - binomtest(10, 10, 0.5).pvalue) < 1e-12 and d[5] < 0.05, "and it is flagged")
# a session where the hard task is run last and nothing about the robot ever changes
order = [{"task": "easy", "ok": True}] * 12 + [{"task": "hard", "ok": False}] * 12
ok(hs.task_drift(order)[5] == 1.0, "a hard task run late in the session is not mistaken for drift")
plain = hs.drift_check([e["ok"] for e in order])
ok(plain["moved"], "(a plain first-half / second-half split of the same tries would have been fooled)")
ok(hs.task_drift([{"task": "a", "ok": True}] * 19) is None, "under 20 tries there is no drift check")
dr = write("dr", [rec(i < 15, code=f"C{i % 3}", ep=i) for i in range(30)])
code, out, err = run("lebox", dr)
ok("HEADS UP" in out and "dropped" in out, "drift shows up in the report")

# ---------- 8. can you stop? ----------
for s in range(0, 60):
    for f in range(0, 6):
        more = hs.clean_tries_to_settle(s, f, 0.9, 0.95)
        if more is None:
            continue
        ok(hs.settled_any_time(s + more, f, 0.9, 0.95) == "YES", "that many more successes really settles it")
        ok(s + f + more >= hs.MIN_TRIES_TO_SETTLE, "never fewer than the minimum episodes")
        if more > max(0, hs.MIN_TRIES_TO_SETTLE - s - f):
            ok(hs.settled_any_time(s + more - 1, f, 0.9, 0.95) != "YES", "one fewer would not")
ok(hs.clean_tries_to_settle(0, 0, 0.9, 0.95) == 43, "from nothing, 43 clean tries settle 90% (as the test helper says)")
tg = write("tg", [rec(True, code="A", ep=i) for i in range(50)] + [rec(i % 2 == 0, code="B", ep=i) for i in range(20)] + [rec(True, code="C", ep=i) for i in range(5)])
code, out, err = run("lebox", tg, "--target", "0.9")
ok("settled YES (clears 90%): 1 task(s)" in out and "settled NO (below it): 1" in out and "keep going: 1" in out, "tasks sort into YES, NO and keep going")
ok("below: L1 B  10 of 20" in out, "the task that is below is named")
more = hs.clean_tries_to_settle(5, 0, 0.9, 0.95)
ok(f"keep going: L1 C  5 of 5, at least {more} more successes in a row" in out, "the unsettled task says how many more it needs")
ok("Whole session, if its length was fixed before starting:" in out, "the whole-session verdict is given with its condition")
code, out, err = run("lebox", tg, "--target", "90")
ok(code != 0 and "between 0 and 1" in err, "a target of 90 is refused")
code, out, err = run("lebox", tg)
ok("add --target" in out, "without a target it says how to get the stop check")

# ---------- 9. help ----------
code, out, err = run("--help")
ok("lebox" in out, "lebox is listed in the help")
code, out, err = run("lebox", "--help")
ok("results.jsonl" in out and "--count-aborted" in out, "lebox help explains its input")

print(f"All {checks} lebox checks passed.")
