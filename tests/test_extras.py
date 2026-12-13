"""Checks for several reasons per try, the drift check and the audit line. Run: python3 test_extras.py"""
import collections, csv, hashlib, importlib.util, os, random, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder that holds howsure.py
HOWSURE = os.path.join(ROOT, "howsure.py")
D = tempfile.mkdtemp()  # test files and pages are written here, not into the repo
spec = importlib.util.spec_from_file_location("howsure", HOWSURE); hs = importlib.util.module_from_spec(spec); spec.loader.exec_module(hs)
from scipy.stats import beta, fisher_exact
from statsmodels.stats.proportion import proportion_confint

checks = 0
def ok(cond, msg):
    global checks
    checks += 1
    if not cond:
        print("FAIL:", msg); sys.exit(1)
def close(a, b, tol=1e-9): return abs(a - b) <= tol * max(1.0, abs(a), abs(b))

def run(*args, cwd=D, answers=None):
    r = subprocess.run([sys.executable, HOWSURE, *args], input=answers, capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout, r.stderr

def write(name, rows, fields=None):
    path = os.path.join(D, name)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields or list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    return path

rng = random.Random(7)
NAMES = ["missed_grasp", "near_miss", "dropped", "wrong_place", "stuck_or_timeout", "collision", "other"]

# ---------- 1. splitting a reason cell ----------
ok(hs.split_reasons("") == [] and hs.split_reasons("  ;; | ") == [], "an empty cell has no reasons")
ok(hs.split_reasons("dropped") == ["dropped"], "one reason stays one reason")
ok(hs.split_reasons("missed_grasp; dropped") == ["missed_grasp", "dropped"], "; splits")
ok(hs.split_reasons("missed_grasp|dropped | other") == ["missed_grasp", "dropped", "other"], "| splits")
ok(hs.split_reasons(" hit   the bin ;dropped ") == ["hit the bin", "dropped"], "spaces are tidied, words kept together")
ok(hs.split_reasons("dropped; Dropped; DROPPED") == ["dropped"], "the same reason twice in one try counts once")
ok(hs.split_reasons("b; a; c") == ["b", "a", "c"], "order is kept: the first one written is the first thing that went wrong")
ok(hs.split_reasons("slipped, then fell") == ["slipped, then fell"], "a comma does not split")

# against a plain count, on thousands of made-up label sets
for _ in range(3000):
    tries = [rng.sample(NAMES, rng.choice([0, 1, 1, 1, 2, 2, 3])) for _ in range(rng.randint(1, 40))]
    cells = [rng.choice(["; ", ";", " | ", "|"]).join(t) for t in tries]
    counts, several = hs.count_reasons(cells)
    want = collections.Counter(name for t in tries for name in (t or ["(no reason given)"]))
    ok(counts == dict(want), "each reason is counted once per try that lists it")
    ok(several == any(len(t) > 1 for t in tries), "the 'more than one reason' flag")
    ok(all(1 <= k <= len(tries) for k in counts.values()), "no reason can be counted in more tries than there are")
    ok(sum(counts.values()) >= len(tries) and (several or sum(counts.values()) == len(tries)), "counts add up to the failed tries unless some list several")
counts, _ = hs.count_reasons(["Dropped", "dropped; other", "DROPPED"])
ok(counts == {"Dropped": 3, "other": 1}, "capital letters do not make a new reason")

# ---------- 2. report with several reasons ----------
for trial in range(60):
    n = rng.randint(20, 80)
    rows, fails = [], []
    for i in range(n):
        if rng.random() < 0.6:
            rows.append({"brain": "act", "success": 1, "reason": ""})
        else:
            t = rng.sample(NAMES, rng.choice([1, 1, 2, 3]))
            fails.append(t)
            rows.append({"brain": "act", "success": 0, "reason": "; ".join(t)})
    if not fails:
        continue
    c, o, e = run("report", write("multi.csv", rows))
    ok(c == 0 and f"({len(fails)} failed tries)" in o, f"report runs on several reasons {e}")
    want = collections.Counter(name for t in fails for name in t)
    for name, k in want.items():
        lo, hi = proportion_confint(k, len(fails), alpha=0.05, method="wilson")
        line = next((l for l in o.splitlines() if l.strip().startswith(name + " ")), "")
        ok(re.search(rf"\b{k}\s+=\s+{re.escape(hs.pct(k / len(fails)))} of failures", line), f"{name}: {k} of {len(fails)} failed tries in '{line}'")
        ok(f"probably {hs.pct(lo)} to {hs.pct(hi)}" in line, f"{name}: range matches statsmodels Wilson")
    ok(("add up to more than 100%" in o) == any(len(t) > 1 for t in fails), "the note shows only when some try lists several reasons")
    ok(f"{sum(r['success'] == 1 for r in rows)} of {n}" in o, "several reasons never change the success count")

# ---------- 3. ship with several reasons ----------
rows = [{"brain": "act", "success": 1, "reason": ""} for _ in range(100)]
rows[5].update(success=0, reason="missed_grasp; collision")
rows[9].update(success=0, reason="dropped")
rows[40].update(success=0, reason="collision | dropped")
rows[77].update(success=0, reason="")
p = write("ship_multi.csv", rows)
c, o, e = run("ship", p, "--target", "0.9", "--out", "multi.html")
page = open(os.path.join(D, "multi.html")).read()
ok(c == 0 and "Verdict: YES" in o, f"ship reads several reasons {e}")
for name, k in (("collision", 2), ("dropped", 2), ("missed_grasp", 1), ("(no reason given)", 1)):
    worst = 1 - beta.ppf(0.05, 100 - k, k + 1)  # exact one-sided upper bound on how often it happens
    ok(re.search(rf"{re.escape(name)}\s+{k} of 100 tries =\s+{k}%\s+could be as high as {re.escape(hs.pct_ceil(worst))}", o), f"ship counts {name} in {k} tries, bound from scipy")
ok("add up to more than the 4 failed tries" in o and "add up to more than the 4 failed tries" in page, "ship says the rows overlap")
ok("<th>What went wrong</th>" in page and "First thing that went wrong" not in page, "the table heading no longer says 'first'")
ok("collision: 2 of 100 tries = 2%" in o, "a rare failure listed second is still counted")
c, o, e = run("ship", p, "--target", "0.9", "--rare", "collision=0.1", "--rare", "dropped=0.1", "--out", "none")
ok(c == 0 and "collision: 2 of 100" in o and "dropped: 2 of 100" in o, "reasons that share a try are each counted")
ok(o.count("limit 10%: NOT YET") == 2 and "Verdict: NOT YET" in o, "a limit counted only from failure reasons can't be met (no YES from missing records)")
single = write("ship_single.csv", [{"brain": "act", "success": 0 if i < 3 else 1, "reason": "dropped" if i < 3 else ""} for i in range(60)])
c, o, e = run("ship", single, "--target", "0.9", "--out", "single.html")
page = open(os.path.join(D, "single.html")).read()
ok("<th>First thing that went wrong</th>" in page and "add up to more" not in page + o, "one reason per try: nothing changes")

# the test helper takes several reasons too
d = tempfile.mkdtemp()
c, o, e = run("test", "--target", "0.9", "--file", "h.csv", cwd=d, answers="n\n1;3\nn\n2; my own, words ;2\nn\n3\nn\n\nq\n")
with open(os.path.join(d, "h.csv"), newline="") as f: saved = list(csv.DictReader(f))
ok(c == 0 and saved[0]["reason"] == "missed_grasp; dropped", f"1;3 saves two reasons, first one first ({saved[0]['reason']!r}) {e}")
ok(saved[1]["reason"] == "near_miss; my own words", f"numbers and own words mix, repeats dropped ({saved[1]['reason']!r})")
ok(saved[2]["reason"] == "dropped" and saved[3]["reason"] == "", "one number and Enter still work as before")
c, o, e = run("report", os.path.join(d, "h.csv"))
ok(c == 0 and "(4 failed tries)" in o and re.search(r"dropped\s+2\s+=\s+50% of failures", o), "report reads what the helper saved")

# ---------- 4. drift: the numbers ----------
ok(hs.drift_check([True] * 19) is None and hs.drift_check([]) is None, "under 20 tries: no drift check")
ok(hs.drift_check([True] * 20) is not None, "20 tries is enough to look")
for _ in range(4000):
    n = rng.randint(20, 200)
    p1, p2 = rng.random(), rng.random()
    out = [rng.random() < (p1 if i < n // 2 else p2) for i in range(n)]
    conf = rng.choice([0.9, 0.95, 0.99])
    d_ = hs.drift_check(out, conf)
    a, b = sum(out[: n // 2]), sum(out[n // 2:])
    ok(d_["first"] == (a, n // 2) and d_["second"] == (b, n - n // 2), "the halves are the first and last half, in order")
    ok(d_["first"][1] + d_["second"][1] == n and d_["first"][0] + d_["second"][0] == sum(out), "no try is lost or counted twice")
    want = fisher_exact([[a, n // 2 - a], [b, n - n // 2 - b]])[1]
    ok(close(d_["luck"], want, 1e-7), f"chance of luck {d_['luck']} vs scipy fisher_exact {want}")
    ok(d_["moved"] == (d_["luck"] < 1 - conf), "the heads-up follows the confidence asked for")
    line = hs.drift_line(d_)
    ok(f"first half {a} of {n // 2}, second half {b} of {n - n // 2}" in line, "the sentence shows both halves")
    if d_["moved"]:
        ok(("dropped" in line) == (b / (n - n // 2) < a / (n // 2)) and ("rose" in line) != ("dropped" in line), "says which way it moved")
    else:
        ok(line.startswith("No sign"), "no heads-up without a real gap")

# a robot that does NOT change must rarely set it off; one that does change must usually be caught
SIMS = 4000
worst_alarm = 0
for rate in (0.5, 0.8, 0.95):
    for n in (20, 40, 100):
        alarms = sum(hs.drift_check([rng.random() < rate for _ in range(n)])["moved"] for _ in range(SIMS))
        worst_alarm = max(worst_alarm, alarms / SIMS)
        ok(alarms / SIMS <= 0.05, f"steady {rate:.0%} robot, {n} tries: false heads-up {alarms / SIMS:.3f} of the time (must be at most 5%)")
caught = sum(hs.drift_check([rng.random() < 0.95 for _ in range(30)] + [rng.random() < 0.6 for _ in range(30)])["moved"] for _ in range(SIMS))
ok(caught / SIMS > 0.8, f"a robot that falls from 95% to 60% halfway is caught {caught / SIMS:.2f} of the time")
slow = sum(hs.drift_check([rng.random() < 0.95 - 0.1 * i / 59 for i in range(60)])["moved"] for _ in range(SIMS))
ok(slow / SIMS < 0.5, "a slow slide of 10 points over 60 tries is mostly NOT caught (the tool says so)")

# ---------- 5. drift: order, report and ship ----------
def as_rows(outcomes, brain="act", run_values=None):
    return [{"run": (run_values[i] if run_values else i + 1), "brain": brain, "success": int(x), "reason": "" if x else "dropped"} for i, x in enumerate(outcomes)]

falling = [True] * 30 + [i % 3 != 0 for i in range(30)]   # 30 of 30, then 20 of 30
p = write("falling.csv", as_rows(falling))
c, o, e = run("report", p)
ok(c == 0 and "Did the robot change during the test?" in o and "HEADS UP. The success rate dropped during the test: first half 30 of 30, second half 20 of 30." in o, f"report flags a drop {o[-500:]} {e}")
ok("Tries taken in the run column" in o, "says which order it used")
c, o, e = run("ship", p, "--target", "0.7", "--out", "falling.html")
page = open(os.path.join(D, "falling.html")).read()
ok(c == 0 and "Drift:     HEADS UP. The success rate dropped" in o and "If that is not the order they were run in, ignore this." in o, "ship flags it on the terminal")
ok("<b>Heads up: The success rate dropped during the test: first half 30 of 30, second half 20 of 30." in page, "and on the page, next to the verdict")
ok(f"(p = {fisher_exact([[30, 0], [20, 10]])[1]:.3f})" in page and "If nothing had changed, a gap this big would show up" in page, "with scipy's number, said the right way round")
ok("Order used: the run column." in page, "the page says which order it used")
tiny = hs.drift_check([True] * 60 + [i % 3 != 0 for i in range(60)])
ok(tiny["luck"] < 0.0005 and "under 0.1% of the time (p = under 0.001)" in hs.drift_line(tiny) and "0.000" not in hs.drift_line(tiny), "a tiny p is never printed as 0.000")

# the same tries shuffled into a different order: same counts, same verdict, no heads-up needed
mixed = falling[:]; random.Random(3).shuffle(mixed)
while hs.drift_check(mixed)["moved"]: random.Random(len(mixed)).shuffle(mixed)
p2 = write("mixed.csv", as_rows(mixed))
c2, o2, e2 = run("ship", p2, "--target", "0.7", "--out", "none")
verdict = lambda text: re.search(r"Verdict: (.+)", text).group(1)
ok(verdict(o) == verdict(o2) and "50 of 60" in o and "50 of 60" in o2, "drift never changes the verdict: it is a warning beside it")
ok("HEADS UP" not in o2 and "No sign the robot changed during the test" in o2, "no heads-up when the failures are spread out")

# the run column decides the order, even if the file was sorted some other way
backwards = as_rows(falling)[::-1]
ordered, how = hs.in_run_order([{"cells": {"run": str(r["run"])}, "ok": bool(r["success"])} for r in backwards])
ok(how == "the run column" and [r["ok"] for r in ordered] == falling, "a file sorted backwards is put back in run order")
c, o, e = run("report", write("backwards.csv", backwards))
ok("first half 30 of 30, second half 20 of 30" in o, "report uses the run column, not the row order")
norun = [{"brain": r["brain"], "success": r["success"], "reason": r["reason"]} for r in as_rows(falling)]
c, o, e = run("report", write("norun.csv", norun))
ok("Tries taken in the order of the rows in the file" in o and "HEADS UP" in o, "no run column: row order is used, and said")
c, o, e = run("report", write("textrun.csv", as_rows(falling, run_values=[f"r{i}" for i in range(60)])))
ok("Tries taken in the order of the rows in the file" in o, "a run column that is not numbers is ignored")
for col in ("order", "try", "trial"):
    rows = [{col: 60 - i, "success": int(x)} for i, x in enumerate(falling[::-1])]
    c, o, e = run("report", write(f"{col}.csv", rows))
    ok(f"Tries taken in the {col} column" in o and "first half 30 of 30" in o, f"a {col} column works too")

# small files and several brains
c, o, e = run("report", write("small.csv", as_rows([True] * 19)))
ok(c == 0 and "Did the robot change" not in o, "under 20 tries the section is left out")
two = as_rows(falling, "old") + as_rows([True] * 40, "new", run_values=list(range(61, 101))) + as_rows([True, False] * 5, "tiny", run_values=list(range(101, 111)))
c, o, e = run("report", write("two.csv", two))
section = o.split("Did the robot change during the test?")[1].split("\n\n")[0]
ok("old   HEADS UP" in section and re.search(r"new\s+No sign", section) and "tiny" not in section, f"one line per brain with 20 or more tries {section}")
c, o, e = run("ship", write("two2.csv", two), "--target", "0.9", "--brain", "new", "--out", "none")
ok("first half 20 of 20, second half 20 of 20" in o and "HEADS UP" not in o, "ship looks only at the brain it was asked about")

# a lerobot folder is simulation grouped by task, not a time order: no drift line
lr_dir = os.path.join(ROOT, "example_lerobot", "checkpoint_new")
c, o, e = run("ship", lr_dir, "--target", "0.5", "--out", "lr.html")
ok(c == 0 and "Drift:" not in o and "during the test" not in open(os.path.join(D, "lr.html")).read(), f"no drift check on lerobot-eval folders {e}")

# ---------- 6. the audit line ----------
c, o, e = run("--version")
ok(c == 0 and o.strip() == f"howsure {hs.VERSION}" and re.fullmatch(r"\d+\.\d+\.\d+", hs.VERSION), "--version prints the version")
p = write("audit.csv", [{"brain": "act", "success": 1 if i % 10 else 0, "reason": "" if i % 10 else "dropped", "collision": 0} for i in range(60)])
digest = hashlib.sha256(open(p, "rb").read()).hexdigest()
ok(hs.file_fingerprint(p) == digest[:12], "the fingerprint is the start of the file's SHA-256")
c, o, e = run("ship", p, "--target", "0.8", "--out", "audit.html")
page = open(os.path.join(D, "audit.html")).read()
ok(c == 0 and f"Audit: howsure {hs.VERSION}, audit.csv SHA-256 starts {digest[:12]}." in o, f"terminal audit line {e}")
audit = re.search(r'<div class="audit">(.*?)</div>', page).group(1)
ok(f"howsure {hs.VERSION}" in audit and f"SHA-256 starts {digest[:12]}" in audit and "data file audit.csv" in audit, "the page names the version, the file and its fingerprint")
ok(re.search(r"made \d{4}-\d\d-\d\d \d\d:\d\d", audit), "and when it was made")
ok("<code>python howsure.py ship audit.csv --target 0.8</code>" in audit, "and the command to run again")
ok(D not in page and os.path.basename(D) not in page, "no folder names on the page (they can hold a person's name)")
ok("<script" not in page.lower() and "http://" not in page and "https://" not in page, "still no scripts and nothing fetched from the web")

# change one cell: the fingerprint changes
rows = list(csv.DictReader(open(p)))
rows[17]["success"] = "0"
p_changed = write("audit_changed.csv", rows)
ok(hs.file_fingerprint(p_changed) != hs.file_fingerprint(p), "one changed cell gives a different fingerprint")
same = os.path.join(D, "copy.csv"); open(same, "wb").write(open(p, "rb").read())
ok(hs.file_fingerprint(same) == hs.file_fingerprint(p), "an exact copy gives the same fingerprint")

# every option that changes the numbers is in the command; the ones that don't are left off
nasty = 'a "b" <i>&c'
p = write("opts.csv", [{"brain": b, "success": 1, "reason": "", "collision": 0} for b in (nasty, "other") for _ in range(40)])
c, o, e = run("--confidence", "0.9", "ship", p, "--target", "0.85", "--brain", nasty, "--rare", "collision=0.1", "--conditions", "SECRET LAB", "--out", "opts.html")
page = open(os.path.join(D, "opts.html")).read()
audit = re.search(r'<div class="audit">(.*?)</div>', page).group(1)
import html as _html, shlex
command = _html.unescape(re.search(r"<code>(.*?)</code>", audit).group(1))
ok(c == 0 and shlex.split(command) == ["python", "howsure.py", "--confidence", "0.9", "ship", "opts.csv", "--target", "0.85", "--brain", nasty, "--rare", "collision=0.1"], f"command rebuilds exactly: {command}")
ok("<i>" not in audit and "SECRET LAB" not in audit, "odd names are escaped; conditions are not repeated in the command")
# running the printed command gives the same verdict and the same fingerprint
c2, o2, e2 = run(*shlex.split(command)[2:], "--out", "none")
ok(c2 == 0 and verdict(o2) == verdict(o) and re.search(r"SHA-256 starts (\w+)", o2).group(1) == re.search(r"SHA-256 starts (\w+)", o).group(1), "the printed command reproduces the report")

# a lerobot folder is fingerprinted by its eval_info.json
c, o, e = run("ship", lr_dir, "--target", "0.5", "--out", "none")
want = hashlib.sha256(open(hs.find_eval_info(lr_dir), "rb").read()).hexdigest()[:12]
ok(c == 0 and f"SHA-256 starts {want}." in o, "a lerobot folder is fingerprinted by its eval_info.json")

# ---------- 7. p-values said the right way round ----------
# A p-value is how often a gap this big shows up when there is NO real difference. It is not the chance the gap is luck.
for args in (["compare", "13", "30", "10", "30"], ["compare", "16", "20", "8", "20"], ["report", os.path.join(ROOT, "example_runs.csv")],
             ["scores", os.path.join(ROOT, "example_scores.csv")], ["lerobot", os.path.join(ROOT, "example_lerobot", "checkpoint_new"), os.path.join(ROOT, "example_lerobot", "checkpoint_old")],
             ["report", os.path.join(D, "falling.csv")], ["ship", os.path.join(D, "falling.csv"), "--target", "0.7", "--out", "none"]):
    c, o, e = run(*args)
    ok(c == 0 and "just luck" not in o.lower() and "really better" not in o, f"old p-value wording is gone from {args[0]}")
c, o, e = run("compare", "13", "30", "10", "30")
want = fisher_exact([[13, 17], [10, 20]])[1]
ok(f"If A and B were equally good, a gap this big would still show up {hs.pct(want)} of the time (p = {want:.3f})." in o, "compare says what p means, matching scipy")
for readme_line in open(os.path.join(ROOT, "README.md"), encoding="utf-8"):
    ok("just luck" not in readme_line.lower() and "really better" not in readme_line, f"README uses the new wording: {readme_line[:60]}")

# near the bar, the share and the p printed must never contradict the verdict
for _ in range(100000):
    alpha = rng.choice([0.05, 0.01, 0.1])
    p = rng.uniform(alpha - 0.002, alpha + 0.002) if rng.random() < 0.7 else rng.random()
    share, shown = hs.how_often(p, alpha), hs.luck(p, alpha)
    sv = 0 if share.startswith("under") else float(share[:-1]) / 100
    lv = 0 if shown.startswith("under") else float(shown)
    ok((p < alpha) == (sv < alpha) == (lv < alpha), f"p={p} alpha={alpha}: '{share}' and '{shown}' agree with the verdict")
for a_s, a_n, b_s, b_n in [(16, 20, 8, 20), (13, 30, 10, 30), (20, 20, 14, 20), (9, 10, 7, 10)]:
    c, o, e = run("compare", str(a_s), str(a_n), str(b_s), str(b_n))
    p = fisher_exact([[a_s, a_n - a_s], [b_s, b_n - b_s]])[1]
    ok(("is better" in o) == (p < 0.05) and ("not sure yet" in o) == (p >= 0.05), f"verdict follows p={p:.4f}")

# ---------- 8. a rare-failure limit needs its own column to be met ----------
for trial in range(300):
    n = rng.randint(30, 400)
    k = min(n, rng.choice([0, 0, 1, 2, rng.randint(0, 40)]))
    rows = [{"brain": "act", "success": 1, "reason": ""} for _ in range(n)]
    for i in rng.sample(range(n), k):
        rows[i].update(success=0, reason=rng.choice(["collision", "collision; dropped", "dropped; collision"]))
    limit = rng.choice([0.01, 0.02, 0.05, 0.1, 0.2])
    p = write("rare_reason.csv", rows)
    c, o, e = run("ship", p, "--target", "0.5", "--rare", f"collision={limit:g}", "--out", "none")
    line = next(l for l in o.splitlines() if l.strip().startswith("collision:"))
    from_column = hs.judge(n - k, n, 1 - limit, 0.95)
    ok(c == 0 and "YES" not in line, f"no YES from reasons alone ({k} of {n}, limit {limit}): {line}")
    ok(line.endswith("NO") == (from_column == "NO"), "a NO from reasons stands, since the true count can only be higher")
    ok("Verdict: YES" not in o, "the overall verdict can't be YES either")
    # the same tries with a real collision column CAN reach YES
    with_col = [dict(r, collision=int("collision" in r["reason"])) for r in rows]
    c, o2, e = run("ship", write("rare_col.csv", with_col), "--target", "0.5", "--rare", f"collision={limit:g}", "--out", "none")
    line2 = next(l for l in o2.splitlines() if l.strip().startswith("collision:"))
    ok(line2.endswith(from_column), f"with a column the limit is judged normally: {line2} vs {from_column}")
c, o, e = run("ship", write("rr.csv", [{"brain": "a", "success": 1, "reason": ""} for _ in range(400)]), "--target", "0.9", "--rare", "collision=0.05", "--out", "rr.html")
page = open(os.path.join(D, "rr.html")).read()
ok("Verdict: NOT YET" in o and "needs its own column" in o and "needs its own column" in page, "the page says why: the limit needs its own column")

# ---------- compare: the size of the gap, with Newcombe's range ----------
from statsmodels.stats.proportion import confint_proportions_2indep
for _ in range(1500):
    an = rng.randint(1, 250); bn = rng.randint(1, 250); a = rng.randint(0, an); b = rng.randint(0, bn); conf = rng.choice([0.9, 0.95, 0.99])
    gap, lo, hi = hs.gap_range(a, an, b, bn, conf)
    L, U = confint_proportions_2indep(a, an, b, bn, method="newcomb", compare="diff", alpha=1 - conf)
    ok(close(gap, a / an - b / bn) and abs(lo - L) < 1e-9 and abs(hi - U) < 1e-9 and lo <= gap <= hi, f"gap_range({a},{an},{b},{bn},{conf}) vs statsmodels")
ok(hs.points(0.2) == "+20" and hs.points(-0.031) == "-3.1" and hs.points(0) == "0", "points wording")
c, o, e = run("compare", "16", "20", "8", "20")
ok(c == 0 and "Gap: A minus B = +40 points  (probably +9.6 to +61.7)" in o, f"compare prints the gap {o}")
c, o, e = run("compare", "500", "1000", "480", "1000")
ok(c == 0 and "Gap: A minus B = +2 points" in o and "not sure yet" in o, "a small gap is shown as small")

# ---------- files saved with ; or tabs (Excel does this in many countries) ----------
ok(hs.separator("brain,success,reason\n") == "," and hs.separator("brain;success;reason\r\n") == ";" and hs.separator("brain\tsuccess\n") == "\t" and hs.separator("success\n") == "," and hs.separator("") == ",", "separator")
rows_ = [{"brain": "act", "spot": f"T{i % 3}", "success": int(i % 7 != 0), "reason": "" if i % 7 else "dropped | missed_grasp", "collision": int(i == 7)} for i in range(40)]
plain = write("sep_comma.csv", rows_)
outs = {}
for mark, name in ((";", "sep_semi.csv"), ("\t", "sep_tab.csv")):
    with open(os.path.join(D, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_[0]), delimiter=mark); w.writeheader(); w.writerows(rows_)
    for cmd in (("ship", "--target", "0.7", "--rare", "collision", "--out", "none"), ("report", "--target", "0.7")):
        c1, o1, e1 = run(cmd[0], plain, *cmd[1:]); c2, o2, e2 = run(cmd[0], os.path.join(D, name), *cmd[1:])
        ok(c1 == 0 and c2 == 0 and re.sub(r"sep_\w+\.csv|SHA-256 starts \w+", "", o1) == re.sub(r"sep_\w+\.csv|SHA-256 starts \w+", "", o2), f"{cmd[0]} reads a {name} file the same as a comma file {e2}")
with open(os.path.join(D, "sc_comma.csv"), "w") as f: f.write("brain,score\n" + "".join(f"{'A' if i % 2 else 'B'},{1 + i * 0.25}\n" for i in range(30)))
with open(os.path.join(D, "sc_semi.csv"), "w") as f: f.write("brain;score\n" + "".join(f"{'A' if i % 2 else 'B'};{str(1 + i * 0.25).replace('.', ',')}\n" for i in range(30)))
c1, o1, e1 = run("scores", "sc_comma.csv"); c2, o2, e2 = run("scores", "sc_semi.csv")
ok(c1 == 0 and c2 == 0 and o1.replace("sc_comma", "X") == o2.replace("sc_semi", "X"), f"scores reads ; files with decimal commas {e2}")
with open(os.path.join(D, "sc_bad.csv"), "w") as f: f.write("brain;score\nA;1,5\nA;x,y\n")
c, o, e = run("scores", "sc_bad.csv")
ok(c != 0 and "line 3: 'x,y' is not a number" in e, "a bad number in a ; file is still named as typed")
run("plan", "--target", "0.9", "--out", "pl.csv")
text = open(os.path.join(D, "pl.csv")).read().replace(",", ";")
with open(os.path.join(D, "pl_semi.csv"), "w", newline="") as f: f.write(text)
c, o, e = run("test", "--target", "0.9", "--file", "pl_semi.csv", answers="q\n")
ok(c == 0 and "Picking up pl_semi.csv: 0 of 36 tries already done." in o, f"a checklist re-saved with ; is still a checklist {e}")

# ---------- a plan says how hard it is to pass, and a finished test does not say "not settled yet" ----------
c, o, e = run("plan", "--target", "0.9", "--out", "pc.csv")
ok(c == 0 and f"one that truly succeeds 95% of the time passes it {hs.about(0.95 ** 36)} of the time" in o and hs.about(0.95 ** 36) == "about 16%", f"plan prints the pass chance {o}")
c, o, e = run("plan", "--target", "0.9", "--failures", "2", "--out", "pc2.csv")
total = int(re.search(r"Tries per brain: (\d+)", o).group(1)); allowed = int(re.search(r"at most (\d+) failure", o).group(1))
ok(f"passes it {hs.about(hs.chance_to_pass(total, allowed, 0.95))} of the time" in o and hs.chance_to_pass(total, allowed, 0.95) > 2 * hs.chance_to_pass(36, 0, 0.95), "allowing failures makes the plan easier to pass")
c, o, e = run("test", "--target", "0.9", "--file", "fin.csv", answers="y\n" * 36)
end = o.split("All tries done:")[1]
ok(c == 0 and "36 of 36 = 100%" in end and "not settled" not in end and "so far" not in end and "YES. 0 failure(s) in 36 tries" in end, f"a finished plan gives one answer {end}")
ok("Pass rule: at most 0 failure(s) in 36 tries." in o and "passes it about 16% of the time" in o, "a new test says its pass rule and pass chance")

# ---------- planning a comparison: the chance of finding a gap, against scipy's Fisher test tried on every outcome ----------
from scipy.stats import binom as sp_binom
def brute_power(n, hi, lo, conf):
    total = 0.0
    for a in range(n + 1):
        for b in range(a):
            if fisher_exact([[a, n - a], [b, n - b]])[1] < 1 - conf:
                total += sp_binom.pmf(a, n, hi) * sp_binom.pmf(b, n, lo)
    return total
for n in (2, 5, 9, 14, 20, 31):
    conf = rng.choice([0.9, 0.95, 0.99]); cut = hs.fisher_cutoffs(n, 1 - conf)
    for t in range(2 * n + 1):
        passing = [a for a in range(t // 2 + 1, min(n, t) + 1) if fisher_exact([[a, n - a], [t - a, n - t + a]])[1] < 1 - conf]
        ok(cut[t] == (min(passing) if passing else n + 1), f"fisher_cutoffs({n}) at total {t}, conf {conf}")
for _ in range(25):
    n = rng.randint(2, 34); lo = rng.uniform(0.05, 0.85); hi = rng.uniform(lo + 0.05, 0.97); conf = rng.choice([0.9, 0.95])
    ok(abs(hs.chance_to_tell(n, hi, lo, conf) - brute_power(n, hi, lo, conf)) < 1e-9, f"chance_to_tell({n},{hi:.3f},{lo:.3f},{conf}) vs scipy")
ok(abs(sum(hs.binomial_weights(3000, 0.5)) - 1) < 1e-12 and close(hs.binomial_weights(50, 0.3)[12], sp_binom.pmf(12, 50, 0.3), 1e-9), "binomial weights hold up at 3,000 tries")
for hi, lo in ((0.8, 0.5), (0.9, 0.6), (0.95, 0.8), (0.6, 0.3), (0.433, 0.333)):
    n, exact, got = hs.tries_to_compare(hi, lo)
    ok(exact and got >= 0.8 and hs.chance_to_tell(n - 1, hi, lo) < 0.8, f"tries_to_compare({hi},{lo}) = {n}: reaches 80%, and one fewer does not")
    ok(hs.tries_to_compare(lo, hi)[0] == n, "the order of the two rates does not matter")
ok(hs.tries_to_compare(0.8, 0.5)[0] == 44 and round(100 * hs.chance_to_tell(20, 0.8, 0.5)) == 41, "80% against 50%: 44 tries each, and 20 each finds it 41% of the time")
n_big, exact_big, _ = hs.tries_to_compare(0.52, 0.5)
ok(not exact_big and 9000 < n_big < 11000, "a tiny gap gets the textbook estimate")
ok(hs.tries_to_compare(0.8, 0.5, 0.95, 0.9)[0] > 44 and hs.tries_to_compare(0.8, 0.5, 0.99)[0] > 44, "asking for more certainty needs more tries")
c, o, e = run("compare-plan", "0.8", "0.5")
ok(c == 0 and "you need about 44 tries each (88 in all) to find the gap about 80% of the time." in o and re.search(r"\n\s+20\s+about 41%\n", o), f"compare-plan prints the answer and the table {o}")
c, o, e = run("compare-plan", "0.52", "0.5")
ok(c == 0 and "textbook estimate" in o and "Tries each   Chance" not in o, "a big plan says it is an estimate")
for bad, needle in ((("0.9", "0.9"), "the same"), (("1", "0.5"), "between 0 and 1"), (("0.8", "0.5", "--chance", "0.3"), "--chance")):
    c, o, e = run("compare-plan", *bad)
    ok(c != 0 and needle in e and "Traceback" not in e, f"compare-plan {bad} gets a short message")

# ---------- 0.7.1: estimates in round numbers, halves rounded up, too few tries for scores ----------
from fractions import Fraction
from decimal import Decimal, ROUND_HALF_UP
ok(hs.pct(45 / 80) == "56.3%" and hs.pct(41 / 80) == "51.3%" and hs.pct(1 / 16) == "6.3%", "a half rounds up, as by hand: 56.25% -> 56.3%")
ok(hs.pct(0.85) == "85%" and hs.pct(17 / 20) == "85%" and hs.pct(1 / 3) == "33.3%" and hs.pct(2 / 3) == "66.7%", "ordinary rates are unchanged")
ok(hs.pct(0.999999) != "100%" and hs.pct(0.0000001) != "0%" and hs.pct(1.0) == "100%" and hs.pct(0.0) == "0%", "nothing is rounded to a misleading 100% or 0%")
for n in range(1, 401):  # every "k of n" up to 400 tries reads as the exact fraction rounded by hand
    for k in range(n + 1):
        by_hand = str((Decimal(100 * k) / Decimal(n)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)).rstrip("0").rstrip(".") if Fraction(100 * k, n).denominator != 1 else str(100 * k // n)
        shown = hs.pct(k / n)[:-1]
        if (by_hand in ("100", "0")) and 0 < k < n:
            ok(shown not in ("100", "0"), f"{k} of {n} is not shown as {by_hand}%")
        else:
            ok(shown == by_hand, f"{k} of {n}: shown {shown}%, by hand {by_hand}%")
ok([hs.round_estimate(n) for n in (7, 44, 401, 999, 1000, 1134, 1601, 1605, 12345, 99950)] == [7, 44, 401, 999, 1000, 1130, 1600, 1610, 12300, 100000], "an estimate keeps three figures")
n56, exact56, _ = hs.tries_to_compare(0.56, 0.51)
ok(n56 == 1600 and not exact56, f"56% against 51% is an estimate of about 1,600 each, got {n56}")
ok(hs.tries_to_compare(0.8, 0.5)[:2] == (44, True), "an exact count is not rounded")
c, o, e = run("compare-plan", "0.56", "0.51")
ok(c == 0 and "you need about 1,600 tries each (3,200 in all)" in o, f"compare-plan prints the round estimate {o}")
ok(close(hs.smallest_p(3, 3), 0.1) and close(hs.smallest_p(4, 4), 2 / 70) and close(hs.smallest_p(2, 3), 0.1) and close(hs.smallest_p(5, 5), 2 / 252), "the smallest chance the shuffle test can give")
ok(hs.tries_each_to_settle(0.95) == 4 and hs.tries_each_to_settle(0.99) == 5 and hs.tries_each_to_settle(0.9) == 4, "fewest tries each for a clean gap to pass")
for na, nb in ((2, 2), (3, 3), (4, 4), (5, 5), (2, 5), (3, 4), (2, 30)):  # the floor is the real floor: a gap with no overlap gives exactly this p
    ok(close(hs.permutation_p([10.0 + i for i in range(na)], [float(i) / 10 for i in range(nb)]), hs.smallest_p(na, nb)), f"no overlap, {na} against {nb}, gives the floor")
# made-up scores: two groups that do not overlap
few = write("few.csv", [{"brain": b, "score": v} for b, vs in (("new", (0.82, 0.79, 0.84)), ("old", (0.61, 0.58, 0.64))) for v in vs])
c, o, e = run("scores", few)
ok(c == 0 and "not sure yet" in o and "With only 3 tries each, even a gap with no overlap shows up 10% of the time by chance," in o and "Run at least 4 tries of each." in o, f"3 against 3 says it can't be settled {o}")
c, o, e = run("--confidence", "0.99", "scores", few)
ok(c == 0 and "Run at least 5 tries of each." in o, "at 99% confidence it asks for 5 each")
more = write("more.csv", [{"brain": b, "score": v} for b, vs in (("new", (0.82, 0.79, 0.84, 0.81)), ("old", (0.61, 0.58, 0.64, 0.6))) for v in vs])
c, o, e = run("scores", more)
ok(c == 0 and "new is better than old" in o and "With only" not in o, f"4 against 4 with no overlap passes, and gets no warning {o}")
uneven = write("uneven.csv", [{"brain": b, "score": v} for b, vs in (("new", (0.82, 0.79)), ("old", (0.61, 0.58, 0.64))) for v in vs])
c, o, e = run("scores", uneven)
ok(c == 0 and "With only 2 and 3 tries," in o, f"uneven groups are named as they are {o}")

# ---------- hints name the command the person really typed ----------
import shutil
c, o, e = run("--help")
ok(c == 0 and "python howsure.py range 17 20" in o, "run from the file, the help says python howsure.py")
c, o, e = run("plan", "--target", "0.9", "--out", "hint_plan.csv")
ok(c == 0 and "Then: python howsure.py report hint_plan.csv" in o, f"run from the file, the next-step hint says python howsure.py {o}")
installed = os.path.join(D, "bin"); os.makedirs(installed, exist_ok=True)
as_command = os.path.join(installed, "howsure")  # what `pip install howsure` puts on the path: no .py at the end
shutil.copyfile(HOWSURE, as_command)
def run_installed(*args):
    r = subprocess.run([sys.executable, as_command, *args], capture_output=True, text=True, cwd=D)
    return r.returncode, r.stdout, r.stderr
c, o, e = run_installed("--help")
ok(c == 0 and "howsure range 17 20" in o and "python howsure.py" not in o, "installed with pip, the help says howsure")
c, o, e = run_installed("plan", "--target", "0.9", "--out", "hint_plan2.csv")
ok(c == 0 and "Then: howsure report hint_plan2.csv" in o and "python howsure.py" not in o, f"installed with pip, the next-step hint says howsure {o}")
c, o, e = run_installed("range", "17", "20")
ok(c == 0 and "between 64% and 94.8%" in o, "the installed command gives the same answer")

print(f"steady robot: false drift heads-up at most {100 * worst_alarm:.1f}% of the time (must be at most 5%); 95% -> 60% drop caught {100 * caught / SIMS:.0f}%")
print(f"All {checks} extras checks passed.")
