"""Checks for `howsure log` and `howsure check`. Run: python3 test_check.py   (needs: pip install scipy)"""
import csv, importlib.util, json, os, random, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder that holds howsure.py
HOWSURE = os.path.join(ROOT, "howsure.py")
spec = importlib.util.spec_from_file_location("howsure", HOWSURE); hs = importlib.util.module_from_spec(spec); spec.loader.exec_module(hs)
from scipy.stats import binomtest, fisher_exact

checks = 0
def ok(cond, msg):
    global checks
    checks += 1
    if not cond:
        print("FAIL:", msg); sys.exit(1)
def close(a, b, tol=1e-9): return abs(a - b) <= tol * max(1.0, abs(a), abs(b))

# ---------- 1. the bar for each look: 80% of the allowance first, the rest halved each time, never more than the allowance in total ----------
for conf in (0.9, 0.95, 0.99):
    alpha = 1 - conf
    ok(close(hs.look_bar(conf, 1), 0.8 * alpha), f"first look gets 80% of {alpha}")
    ok(close(hs.look_bar(conf, 2), 0.1 * alpha), "second look gets 10%")
    ok(close(hs.look_bar(conf, 3), 0.05 * alpha), "third look gets 5%")
    total = sum(hs.look_bar(conf, k) for k in range(1, 200))
    ok(total <= alpha * (1 + 1e-12), f"200 looks add up to {total}, over {alpha}")
    ok(all(hs.look_bar(conf, k + 1) < hs.look_bar(conf, k) for k in range(1, 60)), "each look is stricter than the last")
ok(close(hs.look_bar(0.95, 1), 0.04) and close(hs.look_bar(0.95, 2), 0.005) and close(hs.look_bar(0.95, 3), 0.0025), "the numbers in the docstring")

# ---------- 2. matching tries by setup ----------
T = lambda oks, keys: [[o, k, ""] for o, k in zip(oks, keys)]
pairs, lined = hs.match_tries(T([1, 0, 1], ["a", "b", "c"]), T([0, 0, 1], ["c", "a", "b"]))
ok(pairs == [(1, 0), (1, 0), (0, 1)] and lined == 3, f"matched by key whatever the order: {pairs}")
pairs, lined = hs.match_tries(T([1, 0, 1, 1], ["a", "a", "b", "b"]), T([0, 1, 0, 0], ["b", "a", "a", "b"]))
ok(pairs == [(1, 0), (1, 1), (0, 0), (1, 0)] and lined == 4, f"a setup run twice pairs 1st with 1st, 2nd with 2nd: {pairs}")
ok(hs.match_tries(T([1, 0], ["a", "b"]), T([1, 0], ["a", "c"])) == (None, 1), "different setups can't be matched; one lines up")
ok(hs.match_tries(T([1, 0], ["a", "a"]), T([1, 0, 1], ["a", "a", "a"])) == (None, 2), "a setup run more often in one version can't be matched")
ok(hs.match_tries(T([1, 0], [None, None]), T([1, 0], ["a", "b"])) == (None, 0), "no keys, no matching")
ok(hs.match_tries(T([1, 0], ["a", "b"]), T([1], ["a"])) == (None, 1), "different lengths can't be matched")

# ---------- 3. the p-values are the textbook ones (scipy), matched and unmatched ----------
rng = random.Random(7)
for _ in range(1500):
    n_old, n_new = rng.randint(1, 120), rng.randint(1, 120)
    old = [[rng.random() < 0.8, None, ""] for _ in range(n_old)]
    new = [[rng.random() < rng.choice([0.5, 0.8, 0.95]), None, ""] for _ in range(n_new)]
    f = hs.check_facts(old, new, plan=False)
    so, sn = sum(t[0] for t in old), sum(t[0] for t in new)
    ref = fisher_exact([[sn, n_new - sn], [so, n_old - so]])[1]
    ok(f["pairs"] is None and close(f["p"], ref, 1e-7), f"unmatched p {f['p']} vs scipy {ref}")
    ok(f["old"] == (so, n_old) and f["new"] == (sn, n_new), "counts")
for _ in range(1500):
    n = rng.randint(1, 150)
    keys = [f"s{i % rng.choice([n, n, max(1, n // 3)])}" for i in range(n)]
    old = [[rng.random() < 0.8, k, ""] for k in keys]
    shuffled = keys[:]; rng.shuffle(shuffled)
    new = [[rng.random() < rng.choice([0.5, 0.8, 0.95]), k, ""] for k in shuffled]
    f = hs.check_facts(old, new, plan=False)
    ok(f["pairs"] is not None and len(f["pairs"]) == n, "same setups are matched")
    a, b = f["only_old"], f["only_new"]
    ref = binomtest(a, a + b, 0.5).pvalue if a + b else 1.0
    ok(close(f["p"], ref, 1e-7), f"matched p {f['p']} vs scipy {ref} ({a} v {b})")
    ok(sum(x for x, _ in f["pairs"]) == f["old"][0] and sum(y for _, y in f["pairs"]) == f["new"][0], "pairs keep every try")

# ---------- 4. the verdict follows the facts ----------
def tries(s, n, keys=False): return [[i < s, f"k{i}" if keys else None, ""] for i in range(n)]
f = hs.check_facts(tries(18, 20), tries(8, 20))
ok(f["verdict"] == "WORSE" and f["p"] < f["bar"], "18/20 then 8/20 is WORSE")
f = hs.check_facts(tries(8, 20), tries(18, 20))
ok(f["verdict"] == "BETTER", "8/20 then 18/20 is BETTER")
f = hs.check_facts(tries(18, 20), tries(16, 20))
ok(f["verdict"] == "CAN'T TELL YET" and f["need"] and f["need"] > 20, "18/20 then 16/20 can't be told apart yet")
ok(close(f["need_from"], 0.9) and close(f["need_to"], 0.8), "the plan is for a 10-point drop from the old rate")
ok(f["need"] == hs.tries_to_compare(0.9, 0.8, 1 - hs.look_bar(0.95, 2))[0], "the plan uses the next look's bar")
f = hs.check_facts(tries(20, 20), tries(20, 20))
ok(f["verdict"] == "CAN'T TELL YET" and close(f["need_from"], 0.99), "20/20 twice is not proof of no change; a perfect score plans from 99%")
f = hs.check_facts(tries(1, 20), tries(1, 20))
ok(f["verdict"] == "CAN'T TELL YET" and f["need_to"] > f["need_from"], "near zero there is no room to drop, so the plan is for a rise")
f = hs.check_facts(tries(1800, 2000), tries(1800, 2000))
ok(f["verdict"] == "NO REAL CHANGE" and -0.1 < f["gap"][1] and f["gap"][2] < 0.1, "1800/2000 twice is NO REAL CHANGE within 10 points")
f = hs.check_facts(tries(1800, 2000), tries(1800, 2000), margin=0.01)
ok(f["verdict"] == "CAN'T TELL YET", "...but not within 1 point")
f = hs.check_facts(tries(3, 3), tries(0, 3))
ok(f["verdict"] == "CAN'T TELL YET" and not f["can_ever"], "3 tries each can never clear the bar")
f = hs.check_facts(tries(4, 4, True), tries(0, 4, True))
ok(f["pairs"] is not None and not f["can_ever"] and f["verdict"] == "CAN'T TELL YET", "4 matched pairs can never clear the bar (smallest p is 0.125)")
ok(hs.check_facts(tries(20, 20), tries(0, 20))["can_ever"], "20 each can")
for n in range(1, 14):
    for m in range(1, 14):
        ok(close(hs.smallest_p(n, m), hs.fisher_two_sided(n, n, 0, m)) and close(hs.smallest_p(n, m), hs.fisher_two_sided(0, n, m, m)), f"the smallest p for {n} and {m} tries is the all-against-none table")
# the same data looked at a second time needs a clearer gap
f1 = hs.check_facts(tries(18, 20), tries(11, 20), look=1); f2 = hs.check_facts(tries(18, 20), tries(11, 20), look=2)
ok(f1["verdict"] == "WORSE" and f2["verdict"] == "CAN'T TELL YET" and close(f1["p"], f2["p"]), "p = 0.031 passes the first look, not the second")
# matched: only the disagreements count, and the direction comes from them
old = [[True, f"k{i}", ""] for i in range(18)]; new = [[i >= 7, f"k{i}", ""] for i in range(18)]
f = hs.check_facts(old, new)
ok(f["only_old"] == 7 and f["only_new"] == 0 and close(f["p"], 0.015625) and f["verdict"] == "WORSE", "7 against 0 disagreements: p = 0.0156, WORSE")
for bad in (0, 1, -0.1, 1.5):
    try: hs.check_facts(tries(5, 10), tries(5, 10), margin=bad); ok(False, f"margin {bad} accepted")
    except ValueError: ok(True, "")
try: hs.check_facts([], tries(5, 10)); ok(False, "empty test accepted")
except ValueError: ok(True, "")

# ---------- 5. simulated teams: false alarms stay under 5% however often they look ----------
def simulate(rate_old, rate_new, sizes, matched, runs, seed, naive=False, margin=0.1):
    """Each run: test both versions, check, add tries, check again... Returns the share of runs ending in each verdict."""
    r = random.Random(seed); ended = {"WORSE": 0, "BETTER": 0, "NO REAL CHANGE": 0, "CAN'T TELL YET": 0}
    for _ in range(runs):
        old, new, verdict = [], [], "CAN'T TELL YET"
        for look, size in enumerate(sizes, start=1):
            while len(old) < size:
                i = len(old)
                if matched:  # some setups are harder than others for both versions, as on a real bench
                    hard = r.random() < 0.3
                    shift = -0.15 if hard else 0.15 * 0.3 / 0.7
                    old.append([r.random() < min(1, max(0, rate_old + shift)), f"s{i}", ""])
                    new.append([r.random() < min(1, max(0, rate_new + shift)), f"s{i}", ""])
                else:
                    old.append([r.random() < rate_old, None, ""]); new.append([r.random() < rate_new, None, ""])
            f = hs.check_facts(old, new, margin=margin, look=1 if naive else look, plan=False)
            verdict = f["verdict"]
            if naive and f["p"] < 0.05: verdict = "ALARM"
            if verdict != "CAN'T TELL YET": break
        ended[verdict] = ended.get(verdict, 0) + 1
    return {k: v / runs for k, v in ended.items()}

RUNS = 2000
worst_single = worst_topup = 0.0
for matched in (False, True):
    for rate in (0.5, 0.7, 0.9, 0.97):
        for n in (20, 50):
            out = simulate(rate, rate, [n], matched, RUNS, seed=int(rate * 1000) + 7 * n + matched)
            alarms = out["WORSE"] + out["BETTER"]
            worst_single = max(worst_single, alarms)
            ok(alarms <= 0.04 + 0.012, f"one look, nothing changed ({rate}, {n} tries, matched={matched}): {alarms:.3f} false alarms")
        out = simulate(rate, rate, [20, 40, 80, 160], matched, RUNS, seed=int(rate * 100) + matched)
        alarms = out["WORSE"] + out["BETTER"]
        worst_topup = max(worst_topup, alarms)
        ok(alarms <= 0.05 + 0.012, f"four looks, nothing changed ({rate}, matched={matched}): {alarms:.3f} false alarms")
# without the stricter bar, looking after every top-up raises too many false alarms: the reason the bar exists
naive = simulate(0.7, 0.7, [20, 30, 40, 60, 80, 120, 160], True, RUNS, seed=5, naive=True).get("ALARM", 0)
ok(naive > 0.06, f"peeking with a fixed 0.05 bar should break the 5% promise, got {naive:.3f}")
# a real drop is caught, and never called an improvement
out = simulate(0.9, 0.6, [50], False, RUNS, seed=11)
ok(out["WORSE"] > 0.8 and out["BETTER"] == 0, f"90% to 60% with 50 tries each: caught {out['WORSE']:.2f} of the time")
out = simulate(0.9, 0.6, [50], True, RUNS, seed=12)
ok(out["WORSE"] > 0.8 and out["BETTER"] == 0, f"...and matched: {out['WORSE']:.2f}")
out = simulate(0.9, 0.8, [20, 100, 350], False, 500, seed=13)
ok(out["WORSE"] > 0.7, f"90% to 80%, topping up to the planned 350: caught {out['WORSE']:.2f} of the time")
# NO REAL CHANGE is rarely said when the change is bigger than the margin, and is reachable when nothing changed
out = simulate(0.9, 0.75, [400], False, 600, seed=14)
ok(out["NO REAL CHANGE"] <= 0.01, f"a real 15-point drop called NO REAL CHANGE {out['NO REAL CHANGE']:.3f} of the time")
out = simulate(0.85, 0.74, [100, 400, 1200], False, 250, seed=15)
ok(out["NO REAL CHANGE"] <= 0.05, f"a real 11-point drop called NO REAL CHANGE {out['NO REAL CHANGE']:.3f} of the time")
out = simulate(0.9, 0.9, [600], False, 300, seed=16)
ok(out["NO REAL CHANGE"] > 0.8, f"nothing changed, 600 tries each: NO REAL CHANGE {out['NO REAL CHANGE']:.2f} of the time")

# ---------- 6. the commands, end to end ----------
D = tempfile.mkdtemp()
def run(*args, cwd=D):
    r = subprocess.run([sys.executable, HOWSURE, *args], capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout, r.stderr
def write(name, oks, brain=None, extra=None, header=("brain", "success", "reason")):
    path = os.path.join(D, name)
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(list(header) + (list(extra) if extra else []))
        for i, o in enumerate(oks):
            w.writerow([brain or name[:-4], int(o), "" if o else "dropped"] + ([extra[k][i] for k in extra] if extra else []))
    return path
HIST = os.path.join(D, "howsure_history.json")
def history(): return json.load(open(HIST))

code, out, err = run("check")
ok(code == 2 and "no versions" in err and "log results.csv" in err, f"check with no history explains itself: {err}")
seeds = {"seed": list(range(20))}
write("v1.csv", [1] * 18 + [0] * 2, extra=seeds)
write("v2.csv", [1] * 17 + [0] * 3, extra=seeds)
write("v3.csv", [0] * 14 + [1] * 6, extra=seeds)
code, out, err = run("log", "v1.csv")
ok(code == 0 and "Logged v1: 18 of 20 = 90%" in out and "first version" in out and "seed" in out, out + err)
code, out, err = run("check")
ok(code == 2 and "first version" in err, f"one version has nothing to check against: {err}")
code, out, err = run("log", "v2.csv")
ok(code == 0 and "2 versions" in out, out + err)
h = history()
ok([v["name"] for v in h["versions"]] == ["v1", "v2"] and h["made_by"] == f"howsure {hs.VERSION}", "history holds both versions")
ok(h["versions"][0]["tries"][0] == [1, "0", ""] and h["versions"][0]["tries"][19] == [0, "19", "dropped"] and h["versions"][0]["matched_by"] == "seed", "tries are saved with their key and reason")
ok(h["versions"][0]["file"] == "v1.csv" and len(h["versions"][0]["fingerprint"]) == 12, "file name without folders, and a fingerprint")
code, out, err = run("check")
ok(code == 0 and "Checking v2 against v1" in out and "CAN'T TELL YET" in out and "matched by seed" in out and "Only v1 worked: 1" in out, out + err)
ok("you have 20 and 20" in out and "under 0.04" in out, out)
ok(len(history()["checks"]) == 1 and history()["checks"][0]["look"] == 1, "the look is recorded")
code, out2, err = run("check")
ok(out2 == out and len(history()["checks"]) == 1, "checking the same data again is not a new look")
code, out, err = run("log", "v3.csv")
code, out, err = run("check")
ok(code == 1 and "Checking v3 against v2" in out and "Verdict: WORSE. v3 is worse than v2." in out, f"a regression exits with code 1: {code} {out} {err}")
code, out, err = run("check", "--new", "v1", "--against", "v3")
ok(code == 0 and "Verdict: BETTER. v1 is better than v3." in out, out + err)
code, out, err = run("check", "--new", "nope")
ok(code == 2 and "no version called 'nope'" in err and "v1, v2, v3" in err, err)
code, out, err = run("check", "--new", "v2", "--against", "v2")
ok(code == 2 and "itself" in err, err)
code, out, err = run("check", "--margin", "10")
ok(code == 2 and "--margin" in err, err)

# logging the same name again
code, out, err = run("log", "v3.csv")
ok(code == 0 and "already in" in out and "Nothing changed" in out, out + err)
write("v2.csv", [1] * 17 + [0] * 3 + [1] * 19 + [0], extra={"seed": list(range(40))})
code, out, err = run("log", "v2.csv")
ok(code == 2 and "--update" in err and "20 tries" in err, f"a changed file needs --update: {err}")
ok(len(find := [v for v in history()["versions"] if v["name"] == "v2"][0]["tries"]) == 20, "and the history is untouched")
write("v1.csv", [1] * 18 + [0] * 2 + [1] * 18 + [0] * 2, extra={"seed": list(range(40))})
run("log", "v1.csv", "--update")
code, out, err = run("log", "v2.csv", "--update")
ok(code == 0 and "Updated v2: 36 of 40" in out and "It had 20 tries before." in out, out + err)
ok([v["name"] for v in history()["versions"]] == ["v1", "v2", "v3"], "an updated version keeps its place in the order")
code, out, err = run("check", "--new", "v2")
ok(code == 0 and "Checking v2 against v1" in out and "This is look 2" in out and "under 0.005" in out, f"more tries on the same two versions is look 2: {out} {err}")
last = history()["checks"][-1]
ok(last["look"] == 2 and last["tries"] == [40, 40] and close(last["bar"], 0.005), f"recorded as look 2: {last}")

# files without a key, several brains, --match with two columns, --name, --history, lerobot folders
D2 = tempfile.mkdtemp()
def run2(*args): return run(*args, cwd=D2)
with open(os.path.join(D2, "both.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["model", "success", "dot", "angle"])
    for model, oks in (("ACT", [0] * 18), ("SmolVLA", [1] * 7 + [0] * 11)):
        for i, o in enumerate(oks): w.writerow([model, o, i % 9, "aligned" if i < 9 else "45"])
code, out, err = run2("log", "both.csv")
ok(code == 2 and "2 brains" in err and "--brain" in err, err)
code, out, err = run2("log", "both.csv", "--brain", "ACT")
ok(code == 0 and "Logged ACT: 0 of 18" in out and "can't be matched" in out, f"no key column, so it says so: {out}")
code, out, err = run2("log", "both.csv", "--brain", "ACT", "--match", "dot,angle", "--update", "--name", "act_rushed", "--history", "h.json")
ok(code == 0 and "Logged act_rushed" in out and "dot, angle" in out and os.path.exists(os.path.join(D2, "h.json")), out + err)
code, out, err = run2("log", "both.csv", "--brain", "SmolVLA", "--match", "dot,angle", "--history", "h.json")
ok(code == 0, out + err)
code, out, err = run2("check", "--history", "h.json")
ok(code == 0 and "Only SmolVLA worked: 7" in out and "p = 0.016" in out and "Verdict: BETTER" in out and "matched by dot, angle" in out, f"7 against 0 on the same 18 placements: {out} {err}")
code, out, err = run2("log", "both.csv", "--brain", "ACT", "--match", "nope", "--name", "x")
ok(code == 2 and "no column called nope" in err, err)
code, out, err = run2("log", "missing.csv")
ok(code == 2, "a missing file is a short error, not a traceback")
with open(os.path.join(D2, "bad.json"), "w") as f: f.write("not json")
code, out, err = run2("check", "--history", "bad.json")
ok(code == 2 and "not a howsure history file" in err and "Traceback" not in err, err)
ex = os.path.join(ROOT, "example_lerobot")
code, out, err = run2("log", os.path.join(ex, "checkpoint_old"), "--history", "lr.json")
ok(code == 0 and "Logged checkpoint_old: 60 of 90" in out and "task and seed" in out, out + err)
code, out, err = run2("log", os.path.join(ex, "checkpoint_new"), "--history", "lr.json")
code, out, err = run2("check", "--history", "lr.json")
ok(code == 0 and "matched by task and seed" in out and "Only checkpoint_old worked: 2" in out and "Only checkpoint_new worked: 10" in out and "p = 0.039" in out, out + err)
code, out, err = run2("log", os.path.join(ex, "checkpoint_new"), "--history", "lr.json", "--match", "seed", "--name", "z")
ok(code == 2 and "--match is for CSV" in err, err)
# different setups: falls back to treating every try as independent, and says so
write("a.csv", [1] * 15 + [0] * 5, extra={"seed": list(range(20))})
write("b.csv", [1] * 15 + [0] * 5, extra={"seed": list(range(10, 30))})
os.replace(os.path.join(D, "a.csv"), os.path.join(D2, "a.csv")); os.replace(os.path.join(D, "b.csv"), os.path.join(D2, "b.csv"))
run2("log", "a.csv", "--history", "ab.json"); run2("log", "b.csv", "--history", "ab.json")
code, out, err = run2("check", "--history", "ab.json")
ok(code == 0 and "Only 10 tries share a setup" in out and "independent" in out and "matched tries" not in out, out + err)
# the help text lists both commands
code, out, err = run("--help")
ok("log eval_v2.csv --name v2" in out and "check" in out, "the two commands are in --help")

print(f"All {checks:,} checks passed. Worst false-alarm rate with nothing changed: {worst_single:.3f} on one look, {worst_topup:.3f} over four looks (limit 0.05). Peeking without the stricter bar: {naive:.3f}.")
