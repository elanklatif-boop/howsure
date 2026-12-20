"""Checks for `howsure lerobot`. Run: python3 test_lerobot.py"""
import importlib.util, json, math, os, random, subprocess, sys, itertools

import tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder that holds howsure.py
HOWSURE = os.path.join(ROOT, "howsure.py")
FIX = tempfile.mkdtemp()  # made-up result files are written here, not into the repo

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

hs = load("howsure", HOWSURE)
from scipy.stats import binomtest
from statsmodels.stats.contingency_tables import mcnemar
from statsmodels.stats.proportion import proportion_confint


class lr:
    """The summary numbers lerobot-eval writes next to each result (count, percent, 95% Wilson interval),
    rebuilt here with statsmodels so these checks run without LeRobot installed."""
    @staticmethod
    def wilson_interval(k, n):
        lo, hi = proportion_confint(k, n, alpha=0.05, method="wilson")
        return max(0.0, lo), min(1.0, hi)
    @staticmethod
    def success_summary(successes):
        n, k = len(successes), int(sum(bool(x) for x in successes))
        lo, hi = lr.wilson_interval(k, n)
        return {"n_episodes": n, "n_success": k, "pc_success": 100.0 * k / n, "pc_success_ci95": [100.0 * lo, 100.0 * hi]}

checks = 0
def ok(cond, msg):
    global checks
    checks += 1
    if not cond:
        print("FAIL:", msg); sys.exit(1)

def close(a, b, tol=1e-9): return abs(a - b) <= tol * max(1, abs(a), abs(b))

# ---------- 1. matched test against scipy and statsmodels ----------
for b in range(0, 26):
    for c in range(0, 26):
        mine = hs.matched_luck(b, c)
        if b + c == 0:
            ok(mine == 1.0, "no disagreements -> 1.0")
            continue
        ok(close(mine, binomtest(min(b, c), b + c, 0.5).pvalue, 1e-9), f"scipy binomtest {b},{c}")
        table = [[7, b], [c, 9]]
        ok(close(mine, mcnemar(table, exact=True).pvalue, 1e-9), f"statsmodels mcnemar {b},{c}")
        ok(close(mine, hs.matched_luck(c, b)), "symmetric")
for b, c in [(300, 250), (90, 60), (1000, 900)]:
    ok(close(hs.matched_luck(b, c), mcnemar([[5, b], [c, 5]], exact=True).pvalue, 1e-8), f"large {b},{c}")

# ---------- helpers that write files exactly the way lerobot-eval does ----------
def task_info(group, tid, successes, rewards, seeds, extra_metrics=False):
    """Mirror of lerobot_eval._task_info + eval_one, using LeRobot's real success_summary."""
    per_episode = []
    for i, (s, r, seed) in enumerate(zip(successes, rewards, seeds)):
        ep = {"episode_ix": i, "sum_reward": r, "max_reward": r, "success": s, "seed": seed}
        if extra_metrics: ep["metrics"] = {"tick": 2.0}
        per_episode.append(ep)
    metrics = {"sum_rewards": list(rewards), "max_rewards": list(rewards), "successes": list(successes),
               "video_paths": [], "predicted_video_paths": [], "per_episode": per_episode}
    return {"task_group": group, "task_id": tid, "metrics": metrics, **lr.success_summary(successes)}

def new_format(tasks):
    all_s = [s for t in tasks for s in t["metrics"]["successes"]]
    all_r = [r for t in tasks for r in t["metrics"]["sum_rewards"]]
    groups = {}
    for t in tasks:
        groups.setdefault(t["task_group"], []).extend(t["metrics"]["successes"])
    per_group = {g: {"avg_sum_reward": 0.0, "avg_max_reward": 0.0, "pc_success": 100 * sum(v) / len(v),
                     **{k: lr.success_summary(v)[k] for k in ("n_episodes", "n_success", "pc_success_ci95")},
                     "video_paths": [], "predicted_video_paths": []} for g, v in groups.items()}
    ov = lr.success_summary(all_s)
    overall = {"avg_sum_reward": sum(all_r) / len(all_r) if all_r else float("nan"), "avg_max_reward": float("nan"),
               "pc_success": ov["pc_success"], "n_episodes": ov["n_episodes"], "n_success": ov["n_success"],
               "pc_success_ci95": ov["pc_success_ci95"], "eval_s": 12.3, "eval_ep_s": 0.1,
               "video_paths": [], "predicted_video_paths": []}
    return {"per_task": tasks, "per_group": per_group, "overall": overall}

def write(name, info, descriptions=None):
    d = os.path.join(FIX, name); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "eval_info.json"), "w") as f: json.dump(info, f, indent=2)  # same call lerobot uses
    if descriptions:
        with open(os.path.join(d, "task_descriptions.json"), "w") as f: json.dump(descriptions, f, indent=2)
    return d

def make_run(rng, rates, n, start_seed=1000, group="libero_spatial", shuffle_tasks=False, base=None):
    """One run over len(rates) tasks. With `base`, outcomes are correlated with another run (same seeds)."""
    tasks = []
    for tid, rate in enumerate(rates):
        seeds = [start_seed + i for i in range(n)]
        if base is None:
            succ = [rng.random() < rate for _ in range(n)]
        else:  # easy seeds stay easy: this is what makes matching worth it
            difficulty = base[tid]
            succ = [d < rate for d in difficulty]
        tasks.append(task_info(group, tid, succ, [float(s) for s in succ], seeds))
    if shuffle_tasks: rng.shuffle(tasks)
    return new_format(tasks)

def run(*args):
    r = subprocess.run([sys.executable, HOWSURE, *args], capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr

# ---------- 2. newest layout: counts and ranges agree with LeRobot's own numbers ----------
rng = random.Random(7)
for trial in range(40):
    n_tasks, n = rng.choice([1, 2, 5, 10]), rng.choice([1, 5, 10, 20, 50])
    info = make_run(rng, [rng.random() for _ in range(n_tasks)], n, shuffle_tasks=True)
    d = write(f"new_{trial}", info)
    eps, text = hs.read_lerobot(d)
    ok(len(eps) == info["overall"]["n_episodes"], "episode count matches LeRobot's overall")
    ok(sum(e[1] for e in eps) == info["overall"]["n_success"], "success count matches LeRobot's overall")
    lo, hi = hs.success_range(sum(e[1] for e in eps), len(eps))
    ok(close(100 * lo, info["overall"]["pc_success_ci95"][0]) and close(100 * hi, info["overall"]["pc_success_ci95"][1]),
       "howsure's range equals LeRobot's pc_success_ci95")
    for t in info["per_task"]:
        name = f"{t['task_group']}_{t['task_id']}"
        mine = [e for e in eps if e[0] == name]
        ok(len(mine) == t["n_episodes"] and sum(e[1] for e in mine) == t["n_success"], "per-task counts match LeRobot's")
        ok([e[3] for e in mine] == [ep["seed"] for ep in t["metrics"]["per_episode"]], "seeds read in order")
    ok(hs.read_lerobot(os.path.join(d, "eval_info.json"))[0] == eps, "file path and folder path give the same result")

# ---------- 3. the two older layouts ----------
succ = [True] * 13 + [False] * 17
rng.shuffle(succ)
middle = {"per_task": [{"task_group": "pusht", "task_id": 0, "metrics": {"sum_rewards": [float(s) * 3 for s in succ],
          "max_rewards": [1.0] * 30, "successes": succ, "video_paths": [], "predicted_video_paths": []}}],
          "per_group": {}, "overall": {"pc_success": 100 * 13 / 30, "n_episodes": 30, "avg_sum_reward": float("nan")}}
d_mid = write("middle", middle)
eps, _ = hs.read_lerobot(d_mid)
ok(len(eps) == 30 and sum(e[1] for e in eps) == 13 and all(e[3] is None for e in eps), "middle layout")
ok(all(e[0] == "pusht_0" for e in eps) and eps[0][2] in (0.0, 3.0), "middle layout task name and reward")
old = {"per_episode": [{"episode_ix": i, "sum_reward": 0.5 * i, "max_reward": 1.0, "success": s, "seed": 100000 + i}
       for i, s in enumerate(succ)], "aggregated": {"avg_sum_reward": 7.25, "avg_max_reward": 1.0,
       "pc_success": 100 * 13 / 30, "eval_s": 3.0, "eval_ep_s": 0.1}, "video_paths": ["a.mp4"]}
d_old = write("old", old)
eps, _ = hs.read_lerobot(d_old)
ok(len(eps) == 30 and sum(e[1] for e in eps) == 13 and eps[5][3] == 100005 and eps[4][2] == 2.0, "old layout")
ok("NaN" in open(os.path.join(d_mid, "eval_info.json")).read(), "fixture really contains NaN like lerobot writes")

# ---------- 4. matching by seed ----------
rng = random.Random(11)
rates_a, rates_b = [0.7, 0.5, 0.3], [0.6, 0.4, 0.2]
difficulty = [[rng.random() for _ in range(50)] for _ in rates_a]
a = make_run(rng, rates_a, 50, base=difficulty)
b = make_run(rng, rates_b, 50, base=difficulty, shuffle_tasks=True)   # threaded evals finish tasks in any order
da, db = write("pair_a", a), write("pair_b", b)
ea, eb = hs.read_lerobot(da)[0], hs.read_lerobot(db)[0]
pairs, lined = hs.match_by_seed(ea, eb)
ok(pairs is not None and len(pairs) == 150 and lined == 150, "same seeds -> matched")
# brute-force the pairing independently
look_b = {(t["task_id"], ep["seed"]): ep["success"] for t in b["per_task"] for ep in t["metrics"]["per_episode"]}
brute = [(ep["success"], look_b[(t["task_id"], ep["seed"])]) for t in a["per_task"] for ep in t["metrics"]["per_episode"]]
ok(sorted(pairs) == sorted(brute), "pairs equal an independent pairing")
only_a = sum(x and not y for x, y in pairs); only_b = sum(y and not x for x, y in pairs)
ok(only_b == 0 and only_a == sum(x for x, _ in pairs) - sum(y for _, y in pairs), "nested outcomes: B never wins alone")
c = make_run(rng, rates_b, 50, start_seed=5000)
dc = write("other_seeds", c)
ok(hs.match_by_seed(ea, hs.read_lerobot(dc)[0]) == (None, 0), "different seeds -> not matched")
half = make_run(rng, rates_b, 50, start_seed=1025)
ok(hs.match_by_seed(ea, hs.read_lerobot(write("half_overlap", half))[0]) == (None, 75), "partial overlap -> not matched, counted")
dup = json.loads(json.dumps(a)); dup["per_task"][0]["metrics"]["per_episode"][1]["seed"] = dup["per_task"][0]["metrics"]["per_episode"][0]["seed"]
ok(hs.match_by_seed(hs.read_lerobot(write("dup", dup))[0], eb)[0] is None, "a seed used twice -> not matched")
none = json.loads(json.dumps(a))
for t in none["per_task"]:
    for ep in t["metrics"]["per_episode"]: ep["seed"] = None
ok(hs.match_by_seed(hs.read_lerobot(write("noseed", none))[0], eb) == (None, 0), "no seeds -> not matched")
ok(hs.match_by_seed(hs.read_lerobot(d_mid)[0], hs.read_lerobot(d_mid)[0]) == (None, 0), "middle layout has no seeds")
fewer = json.loads(json.dumps(b)); fewer["per_task"] = fewer["per_task"][:2]
ok(hs.match_by_seed(ea, hs.read_lerobot(write("fewer", fewer))[0])[0] is None, "different task sets -> not matched")

# ---------- 5. what the command prints ----------
code, out, err = run("lerobot", da, db)
ok(code == 0, f"two runs exit 0: {err}")
sa, sb = sum(e[1] for e in ea), sum(e[1] for e in eb)
ok(f"{sa} of 150" in out and f"{sb} of 150" in out, "both totals printed")
ok("same 150 seeds" in out and f"Only pair_a succeeded: {only_a}" in out and "Only pair_b succeeded: 0" in out, "matched counts printed")
ok(f"(p = {hs.luck(hs.matched_luck(only_a, 0), 0.05)}).  (matched episodes)" in out and "0.000" not in out, "matched p printed, never 0.000")
ok(f"Ignoring the matching, p would be {hs.luck(hs.fisher_two_sided(sa, 150, sb, 150), 0.05)}." in out, "unmatched p printed too")
ok("pair_a is better than pair_b" in out, "verdict")
ok(out.index("pair_a") < out.index("pair_b"), "better run listed first")
code, out2, _ = run("lerobot", db, da)
ok(code == 0 and out2.split("\n", 1)[1] == out.split("\n", 1)[1], "order of arguments does not change the answer")
code, out, _ = run("lerobot", da, dc)
ok(code == 0 and "don't share seeds" in out and "matched episodes" not in out, "unmatched path")
ok(f"(p = {hs.luck(hs.fisher_two_sided(sa, 150, sum(e[1] for e in hs.read_lerobot(dc)[0]), 150), 0.05)})" in out, "Fisher p on unmatched")
code, out, _ = run("lerobot", da, da.replace("pair_a", "half_overlap"))
ok(code == 0 and "Only 75 episodes share a task and seed" in out, "partial overlap note")

desc = {"libero_spatial_0": "pick up the black bowl between the plate and the ramekin and place it on the plate",
        "libero_spatial_1": "open the drawer"}
d1 = write("single", make_run(random.Random(3), [0.9, 0.5, 0.2], 10), desc)
code, out, err = run("lerobot", d1, "--target", "0.9")
e1 = hs.read_lerobot(d1)[0]
ok(f"   {sum(e[1] for e in hs.read_lerobot(d1)[0])} of 30 = " in out, "single run total printed plainly")
ok(code == 0 and "30 episodes" in out and "Success per task  (3 tasks, lowest first)" in out, f"single run: {err}")
ok("open the drawer" in out and "pick up the black bowl between the plate and the ramekin..." in out, "task text shown, long text cut")
ok("Few episodes per task" in out and "Can you claim at least 90% success?" in out, "notes and target")
lines = [l for l in out.splitlines() if l.strip().startswith("libero_spatial_")]
rates = [int(l.split()[1]) / int(l.split()[3]) for l in lines]
ok(hs.luck(0.0004) == "under 0.001" and hs.luck(0.0006) == "0.001" and hs.luck(0.0639) == "0.064" and hs.luck(1.0) == "1.000", "luck formatting")
ok(len(lines) == 3 and rates == sorted(rates), "tasks listed lowest first")
ok("2. Success per task" in out and "3. Can you claim" in out and "run_a run_b" in out, "sections numbered 1,2,3")
code, out, _ = run("lerobot", d_old)
ok(code == 0 and "13 of 30" in out and "Success per task" not in out and "43.3%" in out, "old layout prints, no task table for one task")
lo, hi = hs.success_range(13, 30)
ok(f"probably {hs.pct(lo)} to {hs.pct(hi)}" in out, "range printed")
code, out, _ = run("lerobot", d_mid, d_old)
ok(code == 0 and "no gap at all" in out, "equal runs -> no gap verdict")
code, out, _ = run("--confidence", "0.9", "lerobot", d_old)
lo, hi = hs.success_range(13, 30, 0.9)
ok(code == 0 and f"probably {hs.pct(lo)} to {hs.pct(hi)}" in out and "90% confidence" in out, "--confidence respected")

# many tasks: capped at 15 unless --all-tasks
big = write("big", make_run(random.Random(5), [i / 40 for i in range(40)], 10))
code, out, _ = run("lerobot", big)
ok(code == 0 and len([l for l in out.splitlines() if l.strip().startswith("libero_spatial_")]) == 15 and "25 more tasks" in out, "15 task cap")
code, out, _ = run("lerobot", big, "--all-tasks")
ok(len([l for l in out.splitlines() if l.strip().startswith("libero_spatial_")]) == 40, "--all-tasks")
big2 = write("big2", make_run(random.Random(6), [i / 40 for i in range(40)], 10))
code, out, _ = run("lerobot", big, big2)
gaps = [abs(int(l.split()[-2])) for l in out.splitlines() if l.strip().startswith("libero_spatial_")]
ok(code == 0 and len(gaps) == 15 and gaps == sorted(gaps, reverse=True), "gap table sorted, capped")
three = write("third", make_run(random.Random(8), [0.1] * 40, 10))
code, out, _ = run("lerobot", big, big2, three, "--target", "0.5")
ok(code == 0 and "3 runs, 1200 episodes" in out and out.count("NO.") + out.count("YES.") + out.count("NOT YET.") == 3, "three runs")

# nested output folder, like outputs/eval/2026-12-03/12-00-00_pusht_act/eval_info.json
nested = os.path.join(FIX, "outputs", "eval", "2026-12-03", "12-00-00_pusht_act"); os.makedirs(nested, exist_ok=True)
json.dump(old, open(os.path.join(nested, "eval_info.json"), "w"))
code, out, _ = run("lerobot", os.path.join(FIX, "outputs"))
ok(code == 0 and "13 of 30" in out, "finds the one eval_info.json below a folder")

# ---------- 6. mistakes get a short message, not a traceback ----------
for args, needle in [
    (["lerobot", os.path.join(FIX, "nope")], "does not exist"),
    (["lerobot", FIX], "eval runs. Name the one"),
    (["lerobot", da, da], "listed twice"),
    (["lerobot", d1, "--target", "1.5"], "--target must be between 0 and 1"),
]:
    code, out, err = run(*args)
    ok(code != 0 and needle in err and "Traceback" not in err, f"error message for {args[1:]}: {err[-200:]}")
empty = os.path.join(FIX, "empty_dir"); os.makedirs(empty, exist_ok=True)
bad = os.path.join(FIX, "bad"); os.makedirs(bad, exist_ok=True); open(os.path.join(bad, "eval_info.json"), "w").write("{not json")
other = os.path.join(FIX, "otherjson"); os.makedirs(other, exist_ok=True); json.dump({"hello": 1}, open(os.path.join(other, "eval_info.json"), "w"))
lst = os.path.join(FIX, "listjson"); os.makedirs(lst, exist_ok=True); json.dump([1, 2], open(os.path.join(lst, "eval_info.json"), "w"))
zero = write("zero", {"per_task": [], "per_group": {}, "overall": {}})
for d, needle in [(empty, "no eval_info.json"), (bad, "not valid JSON"), (other, "does not look like"), (lst, "does not look like"), (zero, "no episodes")]:
    code, out, err = run("lerobot", d)
    ok(code != 0 and needle in err and "Traceback" not in err, f"error for {os.path.basename(d)}: {err[-200:]}")

# thousands of episodes must not crash (this used to overflow)
huge_a = write("huge_a", make_run(random.Random(1), [0.55] * 40, 50))
huge_b = write("huge_b", make_run(random.Random(2), [0.50] * 40, 50))
code, out, err = run("lerobot", huge_a, huge_b, "--target", "0.5")
ok(code == 0 and "same 2000 seeds" in out and "Traceback" not in err, f"2000 episodes each: {err[-300:]}")
ea_, eb_ = hs.read_lerobot(huge_a)[0], hs.read_lerobot(huge_b)[0]
pr, _ = hs.match_by_seed(ea_, eb_)
oa, ob = sum(x and not y for x, y in pr), sum(y and not x for x, y in pr)
ok(close(hs.matched_luck(oa, ob), binomtest(min(oa, ob), oa + ob, 0.5).pvalue, 1e-9) and oa + ob > 900, f"big matched test equals scipy ({oa},{ob})")
for k, n, q in [(1000, 2000, 0.1), (150, 2000, 0.1), (400, 5000, 0.05), (100, 100000, 0.001), (180, 2000, 0.1), (1200, 2400, 0.5)]:
    from scipy.stats import binom
    ok(close(hs.binom_cdf(k, n, q), binom.cdf(k, n, q), 1e-8), f"binom_cdf({k},{n},{q}) equals scipy")

# ---------- 7. the matched test behaves: false alarms stay under 5%, and it is sharper than ignoring the matching ----------
rng = random.Random(2026)
false_alarm = matched_wins = fisher_wins = 0
SIMS = 2000
for _ in range(SIMS):
    diff = [rng.random() for _ in range(50)]
    # equally good brains: each succeeds when its own noisy view of the difficulty is under 0.5
    x = [d + rng.gauss(0, 0.15) < 0.5 for d in diff]; y = [d + rng.gauss(0, 0.15) < 0.5 for d in diff]
    false_alarm += hs.matched_luck(sum(p and not q for p, q in zip(x, y)), sum(q and not p for p, q in zip(x, y))) < 0.05
    # B really better by a fixed amount
    y2 = [d + rng.gauss(0, 0.15) < 0.68 for d in diff]
    matched_wins += hs.matched_luck(sum(p and not q for p, q in zip(x, y2)), sum(q and not p for p, q in zip(x, y2))) < 0.05
    fisher_wins += hs.fisher_two_sided(sum(x), 50, sum(y2), 50) < 0.05
ok(false_alarm / SIMS <= 0.05, f"false alarm rate {false_alarm / SIMS:.3f} must be at most 5%")
ok(matched_wins > fisher_wins, f"matched test finds real gaps more often ({matched_wins} vs {fisher_wins} of {SIMS})")
print(f"false alarms {100 * false_alarm / SIMS:.1f}%  |  real gap found: matched {100 * matched_wins / SIMS:.0f}%, unmatched {100 * fisher_wins / SIMS:.0f}%")

# ---------- tasks that clearly differ: one range over all episodes only describes this mix of tasks ----------
split = [(0, 10)] * 5 + [(10, 10)] * 5
got = hs.tasks_clearly_differ(split)
ok(got is not None and got[0] < got[1], "five tasks at 0 of 10 and five at 10 of 10 clearly differ")
strict = 1 - 0.05 / 10
ok(close(got[0], hs.success_range(0, 10, strict)[1]) and close(got[1], hs.success_range(10, 10, strict)[0]), "bounds are the stricter ranges of the weakest and strongest task")
ok(hs.tasks_clearly_differ([(9, 10)] * 10) is None and hs.tasks_clearly_differ([(7, 10), (9, 10), (8, 10)]) is None, "similar tasks are not flagged")
ok(hs.tasks_clearly_differ([(5, 10)]) is None and hs.tasks_clearly_differ([]) is None, "one task or none is never flagged")
ok(hs.tasks_clearly_differ([(0, 10), (10, 10)]) is not None and hs.tasks_clearly_differ([(0, 10), (10, 10)] + [(5, 10)] * 48) is None, "the same two tasks among 50 small ones are not enough: the bar rises with the number of tasks")
ok(hs.tasks_clearly_differ([(0, 30), (30, 30)], 0.99) is not None, "other confidence levels work")

rng = random.Random(11)
spread = write("spread", make_run(rng, [0.02] * 5 + [0.98] * 5, 20))
code, out, err = run("lerobot", spread)
ok(code == 0 and "These tasks clearly differ" in out and "you have 10 tasks of evidence, not 200 separate tries." in out, f"warning printed for a run whose tasks differ: {err}")
ok(out.index("These tasks clearly differ") > out.index("2. Success per task"), "warning sits under the task table")
alike = write("alike", make_run(rng, [0.8] * 10, 20))
code, out, _ = run("lerobot", alike)
ok(code == 0 and "These tasks clearly differ" not in out, "no warning when the tasks are alike")
code, out, _ = run("lerobot", spread, alike)
ok(code == 0 and "These tasks clearly differ" not in out, "comparing two runs prints no task warning")

# how often it cries wolf when every task really has the same success rate
worst_alarm = 0.0
for rate in (0.1, 0.5, 0.9):
    for k in (2, 5, 10, 50):
        for n in (5, 10, 20, 50):
            alarms = sum(hs.tasks_clearly_differ([(sum(rng.random() < rate for _ in range(n)), n) for _ in range(k)]) is not None for _ in range(400))
            worst_alarm = max(worst_alarm, alarms / 400)
ok(worst_alarm <= 0.05, f"task warning false alarm rate {worst_alarm:.3f} must be at most 5%")
# and it does fire when tasks really differ
found = sum(hs.tasks_clearly_differ([(sum(rng.random() < r for _ in range(20)), 20) for r in [0.2] * 5 + [0.9] * 5]) is not None for _ in range(400))
ok(found / 400 >= 0.9, f"finds tasks at 20% and 90% ({found} of 400)")
print(f"task warning: worst false alarm {100 * worst_alarm:.1f}%, real difference found {100 * found / 400:.0f}%")
print(f"All {checks} lerobot checks passed.")
