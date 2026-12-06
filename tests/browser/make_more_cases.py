"""Step 1 for scores, lerobot results, plans and the step-by-step test. Then: node compare_more.js"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))  # the folder that holds howsure.py
WORK = os.path.join(HERE, "cases")  # made here, safe to delete
os.makedirs(WORK, exist_ok=True)
sys.path.insert(0, REPO)
import json, random, sys, os, io, contextlib, shlex, hashlib, csv, math, shutil, datetime
import howsure as h
from types import SimpleNamespace as NS
rng = random.Random(777)
ROOT = os.path.join(WORK, "more"); shutil.rmtree(ROOT, ignore_errors=True); os.makedirs(ROOT)
CONFS = [0.9, 0.95, 0.99]
out = {}
def cap(fn, ns):
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf): fn(ns)
        return buf.getvalue().rstrip("\n").split("\n"), None
    except ValueError as e:
        return None, str(e)

# ---- number formatting ----
fm = []
for _ in range(20000):
    x = rng.choice([rng.uniform(-5, 5), rng.uniform(-2000, 20000), rng.uniform(-1, 1) * 10 ** rng.randint(-9, 3), rng.randint(-50, 50) / 8, rng.randint(0, 4000) / 1000, round(rng.uniform(0, 1), rng.randint(1, 4)), float(rng.randint(-3, 1200))])
    fm.append([x, h.num(x), f"{x:g}", f"{x:.3g}", f"{x:.2f}", f"{x:.1f}", f"{x:.0f}"])
out["format"] = fm

# ---- Python's random ----
rr = []
for _ in range(300):
    seed = rng.choice([0, 1, 42, rng.randint(0, 10**6), rng.randint(-10**6, 0), rng.randint(0, 2**70)])
    r = random.Random(seed)
    ns_ = [rng.choice([1, 2, 3, 7, 10, 100, 1000, 2**16, 2**31, 2**32 - 1, rng.randint(1, 10**9)]) for _ in range(30)]
    draws = [r.randrange(n) for n in ns_]
    x = list(range(rng.randint(0, 60))); r.shuffle(x)
    n = rng.randint(1, 200); k = rng.randint(1, n); pop = list(range(n)); smp = r.sample(pop, k)
    rr.append(dict(seed=str(seed), ns=ns_, draws=draws, shuffled=x, n=n, k=k, sample=smp, after=r.randrange(1000)))
out["random"] = rr

# ---- any-time stopping rule ----
st = []
for t in (0.5, 0.8, 0.9, 0.95, 0.99, 0.731):
    for c in CONFS:
        ec = h.early_stop_confidence(c)
        row = []
        for s in range(0, 61):
            for f in range(0, 61):
                v = h.settled_any_time(s, f, t, ec)
                row.append({"YES": 1, "NO": 2, None: 0}[v])
        st.append(dict(t=t, c=c, grid=row))
for _ in range(1500):
    s, f = rng.randint(0, 3000), rng.randint(0, 300); t = rng.choice([0.8, 0.9, 0.95, 0.99, round(rng.uniform(0.05, 0.99), 3)]); c = rng.choice(CONFS)
    st.append(dict(t=t, c=c, s=s, f=f, v={"YES": 1, "NO": 2, None: 0}[h.settled_any_time(s, f, t, h.early_stop_confidence(c))]))
out["settled"] = st

# ---- scores ----
sc = []
os.makedirs(f"{ROOT}/scores")
for k in range(130):
    nb = rng.choice([1, 2, 2, 3, 4]); names = rng.sample(["A", "B", "pi0", "act_v3", "smol vla", "Zed", "x"], nb)
    col = rng.choice(["score", "reward", "time", "Distance "]); bcol = rng.choice(["brain", "policy", "model", None]) if nb == 1 else rng.choice(["brain", "policy", "Model"])
    rows = []
    for nm in names:
        n = rng.choice([1, 2, 3, 4, 5, 6, 8, 9, 12, 20, 35, 60])
        mu = rng.uniform(-5, 2000) if rng.random() < 0.3 else rng.uniform(0, 20); sd = abs(mu) * rng.uniform(0.01, 0.6) + 0.01
        for _ in range(n):
            v = rng.gauss(mu, sd)
            txt = rng.choice([f"{v:.2f}", f"{v:.4f}", str(round(v)), f" {v:.1f} ", f"{v:.3e}"])
            rows.append((nm, txt))
    rng.shuffle(rows)
    if rng.random() < 0.15: rows.insert(rng.randint(0, len(rows)), (names[0], ""))
    bad = rng.random() < 0.08
    if bad: rows.insert(rng.randint(0, len(rows)), (names[0], rng.choice(["abc", "nan", "inf", "1,5"])))
    mark = rng.choice([","] * 6 + [";", ";", "\t"])  # a ; or tab file may write 1,5 for 1.5
    buf = io.StringIO(); w = csv.writer(buf, lineterminator=rng.choice(["\n", "\r\n"]), delimiter=mark)
    w.writerow(([bcol] if bcol else []) + [col])
    for nm, txt in rows: w.writerow(([nm] if bcol else []) + [txt.replace(".", ",") if mark != "," and "e" not in txt and rng.random() < 0.7 else txt])
    name = f"s{k}.csv"; open(f"{ROOT}/scores/{name}", "w", newline="").write(buf.getvalue())
    conf = rng.choice(CONFS); seed = rng.choice([0, 0, 1, 12345]); low = rng.random() < 0.3
    lines, err = cap(h.cmd_scores, NS(file=f"{ROOT}/scores/{name}", confidence=conf, seed=seed, lower_is_better=low))
    if lines:
        lines = [l.replace(f"{ROOT}/scores/", "").replace("Average score per brain", "Average score per policy").replace("Is the top brain really the best?", "Is the top policy really the best?") for l in lines]
    sc.append(dict(file=name, conf=conf, seed=seed, low=low, lines=lines, err=err))
out["scores"] = sc
print("scores done", sum(1 for x in sc if x["lines"]), flush=True)

# ---- lerobot ----
lr = []
LONG = "pick up the small red cube from the left tray and place it carefully into the blue bowl at the back"
def make_run(folder, layout, tasks, eps_per, p, seed_mode, base_seed, desc):
    os.makedirs(folder)
    info = {}
    def ep(i, t):
        ok = rng.random() < p
        d = {"success": rng.choice([ok, int(ok)]), "sum_reward": rng.choice([float(ok), 0.5, None])}
        if seed_mode == "shared": d["seed"] = base_seed + i
        elif seed_mode == "str": d["seed"] = f"s{base_seed + i}"
        elif seed_mode == "dup": d["seed"] = base_seed
        elif seed_mode == "float": d["seed"] = base_seed + i + 0.5
        elif seed_mode == "random": d["seed"] = rng.randint(0, 10**6)
        return d
    if layout == "top":
        info["per_episode"] = [ep(i, 0) for i in range(eps_per)]
    else:
        info["per_task"] = []
        for t in tasks:
            m = {}
            if layout == "ep": m["per_episode"] = [ep(i, t) for i in range(eps_per)]
            else:
                m["successes"] = [rng.random() < p for _ in range(eps_per)]
                if rng.random() < 0.5: m["sum_rewards"] = [1.0] * rng.randint(0, eps_per)
            e = {"task_id": t, "metrics": m}
            if rng.random() < 0.8: e["task_group"] = "grp"
            info["per_task"].append(e)
        if rng.random() < 0.3: info["overall"] = {"pc_success": 50.0}
    json.dump(info, open(f"{folder}/eval_info.json", "w"), indent=rng.choice([None, 2]))
    if desc:
        g = "grp"
        json.dump({f"{g}_{t}": rng.choice(["short text", LONG, LONG[:60], LONG[:61], LONG[:57] + "   " + LONG[57:70]]) for t in tasks}, open(f"{folder}/task_descriptions.json", "w"))
for k in range(450):
    nruns = rng.choice([1, 1, 2, 2, 2, 3])
    layout = rng.choice(["ep", "ep", "lists", "top"])
    ntask = rng.choice([1, 2, 3, 5, 12, 18, 25]); tasks = list(range(ntask)); eps_per = rng.choice([1, 3, 10, 10, 25, 40])
    seed_mode = rng.choice(["shared", "shared", "shared", "str", "dup", "float", "random", "none"])
    base = rng.randint(0, 1000); desc = rng.random() < 0.5
    runs = []
    for r in range(nruns):
        folder = f"{ROOT}/lr/c{k}/{rng.choice(['run', 'ckpt', 'a_long_run_name'])}_{r}"
        t2 = tasks if rng.random() < 0.85 else tasks[: max(1, ntask - 1)]
        e2 = eps_per if rng.random() < 0.85 else eps_per + 1
        make_run(folder, layout, t2, e2, rng.choice([0.2, 0.5, 0.5, 0.8, 0.95, 1.0]), seed_mode if rng.random() < 0.9 else "none", base, desc)
        runs.append(folder)
    conf = rng.choice(CONFS); target = rng.choice([None, 0.5, 0.8, 0.9]); allt = rng.random() < 0.3
    lines, err = cap(h.cmd_lerobot, NS(runs=runs, confidence=conf, target=target, all_tasks=allt))
    if lines:
        if nruns == 1:
            lines[0] = lines[0].replace(runs[0], os.path.basename(runs[0]))
            assert lines[-1].startswith("To check one checkpoint"); lines = lines[:-2]
        lines = [l.replace("Add --all-tasks to see them.", 'Tick "show every task" to see them.') for l in lines]
    case = dict(runs=[os.path.relpath(r, ROOT) for r in runs], conf=conf, target=target, allt=allt, lines=lines, err=err)
    if nruns == 1 and rng.random() < 0.7:  # a ship report from the same run
        t = target or 0.8; path = runs[0]
        try:
            rows, columns = h.read_rows(path)
            b = sorted({r["brain"] for r in rows})[0]
            facts = h.ship_facts(rows, columns, b, t, conf, [])
            cmd = shlex.join(["python", "howsure.py"] + (["--confidence", f"{conf:g}"] if conf != 0.95 else []) + ["ship", os.path.basename(path), "--target", f"{t:g}"])
            audit = dict(version=h.VERSION, made="2031-01-02 12:00", file=os.path.basename(path), fingerprint=h.file_fingerprint(path), command=cmd)
            page = h.ship_page(facts, path, "bench", audit).replace(datetime.date.today().isoformat(), "TODAY")
            case["ship"] = dict(target=t, page=page, audit=audit, verdict=facts["verdict"])
        except ValueError as e:
            case["ship"] = dict(target=t, err=str(e))
    lr.append(case)
out["lerobot"] = lr
print("lerobot done", sum(1 for x in lr if x["lines"]), sum(1 for x in lr if "ship" in x), flush=True)

# ---- plans ----
pl = []
os.makedirs(f"{ROOT}/plan")
for k in range(250):
    t = rng.choice([0.5, 0.8, 0.9, 0.95, 0.99, round(rng.uniform(0.3, 0.97), 2)]); f = rng.choice([0, 0, 1, 2, 3]); c = rng.choice(CONFS)
    spots = rng.choice(["training", "between", "outside", "all", "ALL", "T1,T5,E2", "left, right", "a", "one,two,three,four,five", "x,x", " , "])
    brains = rng.choice(["", "", "act,smolvla", "pi0", 'a "b", c d ,e', "A,B,C"]); seed = rng.choice([0, 0, 1, 7, 2026, -3])
    path = f"{ROOT}/plan/p{k}.csv"
    lines, err = cap(h.cmd_plan, NS(target=t, failures=f, confidence=c, spots=spots, brains=brains, seed=seed, out=path))
    if lines:
        keep = []
        for l in lines:
            keep.append(l.replace("Tries per brain:", "Tries per policy:").replace("Brains: ", "Policies: "))
            if l.startswith("Order is shuffled"): break
        lines = keep
    pl.append(dict(t=t, f=f, c=c, spots=spots, brains=brains, seed=seed, lines=lines, err=err, csv=open(path, newline="").read() if lines else None))
out["plan"] = pl

# ---- the step-by-step test ----
te = []
os.makedirs(f"{ROOT}/test")
def script(n, p):
    a = []
    for _ in range(n):
        r = rng.random()
        if r < 0.04: a.append(rng.choice(["u", "undo", "U"]))
        elif r < 0.07: a.append(rng.choice(["", "maybe", "?"]))
        elif r < 0.07 + p: a.append(rng.choice(["y", "Y", "yes", "1", " y "]))
        else:
            a.append(rng.choice(["n", "N", "no", "0"]))
            a.append(rng.choice(["", "1", "3", "1;3", "2; 2", "dropped, hard", "my own; 2", "9", "slipped", "6|1"]))
    return a
answers_box = []
def fake_ask(prompt):
    print("ASK " + prompt)
    return answers_box.pop(0).strip() if answers_box else None
h.ask = fake_ask
for k in range(260):
    t = rng.choice([0.5, 0.6, 0.8, 0.8, 0.9, 0.9, 0.95]); c = rng.choice(CONFS); f = rng.choice([0, 0, 1, 2])
    spots = rng.choice(["training", "T1,T2", "a,b,c", "outside", "all", "x,x"]); brains = rng.choice(["", "", "", "act,smol", "A,B,C"]); seed = rng.choice([0, 1, 5])
    keep = rng.random() < 0.25; path = f"{ROOT}/test/t{k}.csv"; p = rng.choice([0.3, 0.6, 0.85, 0.97, 1.0])
    phases = []
    for ph in range(rng.choice([1, 1, 2, 3])):
        a = script(rng.choice([3, 10, 40, 120, 400]), p)
        if rng.random() < 0.3: a.insert(rng.randint(0, len(a)), rng.choice(["q", "quit", "Q"]))
        answers_box[:] = list(a)
        lines, err = cap(h.cmd_test, NS(target=t, confidence=c, file=path, failures=f, spots=spots, brains=brains, seed=seed, keep_going=keep))
        if lines: lines = [l.replace(f"{ROOT}/test/", "").replace(" tries per brain.", " tries per policy.") for l in lines]
        phases.append(dict(answers=a, lines=lines, err=err, csv=open(path, newline="").read() if os.path.exists(path) else None))
        if err: break
    te.append(dict(t=t, c=c, f=f, spots=spots, brains=brains, seed=seed, keep=keep, file=f"t{k}.csv", phases=phases))
out["test"] = te
json.dump(out, open(os.path.join(WORK, "cases2.json"), "w"))
print({k: len(v) for k, v in out.items()})
