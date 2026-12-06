"""Step 1 of the browser check: run howsure.py on thousands of made-up inputs and save what it says. Then: node compare.js"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))  # the folder that holds howsure.py
WORK = os.path.join(HERE, "cases")  # made here, safe to delete
os.makedirs(WORK, exist_ok=True)
sys.path.insert(0, REPO)
import json, random, sys, os, io, contextlib, shlex, hashlib
import howsure as h
from types import SimpleNamespace as NS
rng = random.Random(20261205)
D = os.path.join(WORK, "csv"); os.makedirs(D, exist_ok=True)
def run(fn, **kw):
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf): fn(NS(**kw))
        return buf.getvalue().rstrip("\n").split("\n")
    except ValueError as e:
        return ["ERROR"]
cases = {"range": [], "need": [], "compare": [], "matched": [], "ship": []}
def matched_gap(oa, ob, c):
    """Agresti and Min's range for a matched gap, written out separately here to check the page's own version."""
    n = max(1, oa + ob + rng.randint(0, 300))
    z = h.z_for(c); bb, cc, m = oa + 0.5, ob + 0.5, n + 2
    mid = (bb - cc) / m; half = z * ((bb + cc) - (bb - cc) ** 2 / m) ** 0.5 / m
    return dict(n=n, gap=[(oa - ob) / n, max(-1, mid - half), min(1, mid + half)])
CONFS = [0.9, 0.95, 0.99]
for _ in range(3000):
    n = rng.choice([rng.randint(1, 30), rng.randint(1, 300), rng.randint(1, 5000)])
    s = rng.choice([n, 0, rng.randint(0, n), max(0, n - rng.randint(0, 5))])
    c = rng.choice(CONFS)
    cases["range"].append(dict(s=s, n=n, c=c, out=run(h.cmd_range, successes=s, tries=n, confidence=c)))
for _ in range(1500):
    t = rng.choice([0.5, 0.8, 0.9, 0.95, 0.99, 0.999, round(rng.uniform(0.01, 0.995), 3)])
    f = rng.choice([0, 0, 1, 2, 3, 5, 10]); c = rng.choice(CONFS)
    cases["need"].append(dict(t=t, f=f, c=c, out=run(h.cmd_need, target=t, failures=f, confidence=c)))
for _ in range(2500):
    an = rng.choice([rng.randint(1, 40), rng.randint(1, 400)]); bn = rng.choice([an, rng.randint(1, 400)])
    a = rng.randint(0, an); b = rng.randint(0, bn); c = rng.choice(CONFS)
    out = run(h.cmd_compare, a_succ=a, a_tries=an, b_succ=b, b_tries=bn, confidence=c)
    cases["compare"].append(dict(a=a, an=an, b=b, bn=bn, c=c, out=[l.replace("Equally good brains", "Equally good policies") for l in out]))
for _ in range(1500):
    oa, ob = rng.randint(0, 300), rng.randint(0, 300); c = rng.choice(CONFS)
    p = h.matched_luck(oa, ob)
    cases["matched"].append(dict(oa=oa, ob=ob, c=c, p=p, **matched_gap(oa, ob, c), line=h.gap_line(p, 1 - c, "A and B were equally good", "a split this lopsided")))

REASONS = ["missed_grasp", "Missed_Grasp", "dropped", "collision", "near miss", "  wrong   place ", "stuck_or_timeout", "collision; dropped", "dropped|missed_grasp", "Collision"]
def make_csv(k):
    nb = rng.choice([1, 1, 2, 3]); brains = [f"pol{i}" for i in range(nb)]
    n = rng.choice([rng.randint(1, 25), rng.randint(20, 120), rng.randint(100, 400)])
    p = rng.choice([0.5, 0.8, 0.9, 0.95, 0.99, 1.0])
    cols = ["success"]
    if nb > 1 or rng.random() < 0.5: cols.insert(0, rng.choice(["brain", "Policy", "model"]))
    if rng.random() < 0.6: cols.insert(0, rng.choice(["run", "trial", "order"]))
    if rng.random() < 0.6: cols.append(rng.choice(["spot", "position"]))
    if rng.random() < 0.7: cols.append(rng.choice(["reason", "first_failure"]))
    if rng.random() < 0.5: cols.append(rng.choice(["collision", "Collision ", "drop"]))
    if rng.random() < 0.2: cols.append("notes")
    rows = []
    order = list(range(1, n + 1))
    if rng.random() < 0.3: rng.shuffle(order)
    drift = rng.random() < 0.3
    for i in range(n):
        pi = p if not drift or i < n // 2 else p * 0.6
        ok = rng.random() < pi
        row = {}
        for col in cols:
            lc = col.strip().lower()
            if lc in ("run", "trial", "order"): row[col] = str(order[i]) if rng.random() > 0.02 else rng.choice(["", "x", "3.5"])
            elif lc in ("brain", "policy", "model"): row[col] = rng.choice(brains) if rng.random() > 0.03 else ""
            elif lc == "success":
                v = rng.choice(["1", "yes", "True", " ok ", "pass"]) if ok else rng.choice(["0", "no", "False", "fail", " n "])
                if rng.random() < 0.03: v = ""
                row[col] = v
            elif lc in ("spot", "position"): row[col] = f"T{rng.randint(1, rng.choice([3, 6, 12]))}"
            elif lc in ("reason", "first_failure"): row[col] = "" if ok or rng.random() < 0.1 else rng.choice(REASONS)
            elif lc in ("collision", "drop"):
                v = rng.choice(["0"] * 12 + ["1", "2", "yes", "", "0.0"])
                row[col] = v
            else: row[col] = rng.choice(["", "fine", 'said "hi", then left', "line\nbreak"])
        rows.append(row)
    import csv as _csv
    buf = io.StringIO()
    w = _csv.DictWriter(buf, fieldnames=cols, lineterminator=rng.choice(["\n", "\r\n"]), delimiter=rng.choice([","] * 8 + [";", "\t"]))
    w.writeheader()
    for r in rows:
        w.writerow(r)
        if rng.random() < 0.02: buf.write("\n")
    text = buf.getvalue()
    if rng.random() < 0.2: text = "﻿" + text
    path = f"{D}/case{k}.csv"
    open(path, "w", encoding="utf-8", newline="").write(text)
    return path, brains
for k in range(700):
    path, brains = make_csv(k)
    target = rng.choice([0.5, 0.8, 0.9, 0.95, 0.99, round(rng.uniform(0.3, 0.99), 3)])
    conf = rng.choice(CONFS)
    rare = rng.choice([[], [], ["collision"], ["collision=0.02"], ["collision=0.1", "dropped=0.05"], ["drop=0.05"], ["missed_grasp"], ["collision=2%"], ["collision= 10 %", "dropped=5%"], ["collision=%"]])
    brain = rng.choice(brains) if (len(brains) > 1 and rng.random() < 0.9) else rng.choice([None, None, None, rng.choice(brains)])
    res = dict(file=os.path.basename(path), target=target, conf=conf, rare=rare, brain=brain)
    try:
        blanks = []
        rows, columns = h.read_rows(path, blanks=blanks)
        bs = sorted({r["brain"] for r in rows})
        if brain:
            if brain not in bs: raise ValueError("nobrain")
            b = brain
        elif len(bs) == 1: b = bs[0]
        else: raise ValueError("many")
        rows = [r for r in rows if r["brain"] == b]
        asked = h.parse_rare(rare)
        if asked:
            for name, _ in asked:
                if name not in columns and "reason" not in columns: raise ValueError("norare")
            rr = asked
        else:
            rr = [("collision", None)] if columns - {"(tasks)"} else []
        facts = h.ship_facts(rows, columns, b, target, conf, rr, sum(1 for _, whose in blanks if whose == b))
        cmd = shlex.join(["python", "howsure.py"] + (["--confidence", f"{conf:g}"] if conf != 0.95 else []) + ["ship", os.path.basename(path), "--target", f"{target:g}"] + (["--brain", brain] if brain else []) + sum([["--rare", x] for x in rare], []))
        audit = dict(version=h.VERSION, made="2031-01-02 12:00", file=os.path.basename(path), fingerprint=hashlib.sha256(open(path, "rb").read()).hexdigest()[:12], command=cmd)
        import datetime
        cond, tfrom = rng.choice(["lab bench, daylight", ""]), rng.choice(["buyer <spec> & \"v2\"", ""])
        page = h.ship_page(facts, path, cond, audit, tfrom)
        page = page.replace(datetime.date.today().isoformat(), "TODAY")
        def clean(x):
            if isinstance(x, dict): return {k: clean(v) for k, v in x.items()}
            if isinstance(x, (list, tuple)): return [clean(v) for v in x]
            return x
        res.update(ok=True, facts=clean(facts), blanks=len(blanks), page=page, audit=audit, cond=cond, tfrom=tfrom)
    except ValueError as e:
        res.update(ok=False, err=str(e))
    cases["ship"].append(res)

cases["claims"] = []
def claim(s_, n_, t_, c_, rate=True):
    v = h.judge(s_, n_, t_, c_)
    d = dict(s=s_, n=n_, t=t_, c=c_, v=v, say=h.claim_verdict(s_, n_, t_, c_), lo=h.pct_floor(h.at_least(s_, n_, c_), t_), hi=h.pct_ceil(h.at_most(s_, n_, c_), t_))
    if v == "NOT YET":
        fewest = h.tries_needed(t_, 0, c_); r_ = s_ / n_
        d["fewest"] = fewest; d["chance"] = h.about(h.chance_to_pass(fewest, 0, r_))
        if rate and r_ > t_: d["plan"] = h.easier_plan(t_, r_, c_)
    cases["claims"].append(d)
for n_ in range(1, 41):
    for s_ in range(n_ + 1):
        for t_ in (0.05, 0.1, 0.5, 0.75, 0.8, 0.9, 0.95, 0.99):
            for c_ in CONFS:
                claim(s_, n_, t_, c_, rate=(n_ % 5 == 0 and c_ == 0.95))
for _ in range(1500):
    n_ = rng.choice([rng.randint(1, 200), rng.randint(900, 1100), rng.randint(1000, 8000)])
    s_ = max(0, n_ - rng.randint(0, max(1, n_ // 6)))
    claim(s_, n_, rng.choice([0.5, 0.8, 0.9, 0.95, 0.99, round(rng.uniform(0.05, 0.995), 3)]), rng.choice(CONFS), rate=rng.random() < 0.15)
for an in range(1, 9):
    for bn in range(1, 9):
        for a in range(an + 1):
            for b in range(bn + 1):
                for c in CONFS:
                    out = run(h.cmd_compare, a_succ=a, a_tries=an, b_succ=b, b_tries=bn, confidence=c)
                    cases["compare"].append(dict(a=a, an=an, b=b, bn=bn, c=c, out=[l.replace("Equally good brains", "Equally good policies") for l in out]))
for oa in range(0, 31):
    for ob in range(0, 31):
        for c in CONFS:
            p = h.matched_luck(oa, ob)
            cases["matched"].append(dict(oa=oa, ob=ob, c=c, p=p, **matched_gap(oa, ob, c), line=h.gap_line(p, 1 - c, "A and B were equally good", "a split this lopsided")))
cases["cplan"] = []
for k in range(420):
    lo_ = round(rng.uniform(0.02, 0.9), rng.choice([2, 3])); hi_ = min(0.995, round(lo_ + rng.choice([0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.45, rng.uniform(0.01, 0.6)]), rng.choice([2, 3])))
    if rng.random() < 0.05: hi_ = lo_
    c_ = rng.choice(CONFS); ch_ = rng.choice([0.8, 0.8, 0.8, 0.9, 0.5, 0.95, 0.4])
    a_, b_ = (hi_, lo_) if rng.random() < 0.7 else (lo_, hi_)
    d = dict(a=a_, b=b_, c=c_, ch=ch_)
    try:
        n_, exact_, got_ = h.tries_to_compare(a_, b_, c_, ch_)
        d.update(n=n_, exact=exact_, got=got_, lines=[l.replace("both brains", "both policies") for l in run(h.cmd_compare_plan, a_rate=a_, b_rate=b_, confidence=c_, chance=ch_)])
        if k < 150:
            m_ = rng.randint(2, 120); d.update(m=m_, tell=h.chance_to_tell(m_, max(a_, b_), min(a_, b_), c_), cut=h.fisher_cutoffs(m_, 1 - c_))
    except ValueError:
        d.update(n=None)
    cases["cplan"].append(d)
cases["drift"] = []
for _ in range(2500):
    n_ = rng.randint(1, 300); p_ = rng.random()
    o = [rng.random() < (p_ if i < n_ // 2 else p_ * rng.choice([1, 1, 0.5, 1.3])) for i in range(n_)]
    c_ = rng.choice(CONFS)
    d = h.drift_check(o, c_)
    cases["drift"].append(dict(o=[int(x) for x in o], c=c_, line=h.drift_line(d) if d else None, moved=d["moved"] if d else None))
json.dump(cases, open(os.path.join(WORK, "cases.json"), "w"))
print({k: len(v) for k, v in cases.items()}, "ship ok:", sum(c["ok"] for c in cases["ship"]))
