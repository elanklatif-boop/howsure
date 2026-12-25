import sys, random, subprocess, tempfile, math, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder that holds howsure.py
sys.path.insert(0, ROOT)
import howsure as h
import numpy as np
from scipy import stats
ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL", name, detail)

r = random.Random(1)
# 1. bootstrap range ~ scipy bootstrap percentile (Monte Carlo on both sides, so loose tolerance)
for _ in range(30):
    n = r.randint(8, 60); xs = [r.gauss(5, 2) for _ in range(n)]
    lo, hi = h.average_range(xs, 0.95, random.Random(r.random()))
    res = stats.bootstrap((np.array(xs),), np.mean, method="percentile", n_resamples=10000, random_state=r.randint(0, 10**6))
    w = hi - lo
    check("boot_vs_scipy", abs(lo - res.confidence_interval.low) < 0.05 * w + 1e-9 and abs(hi - res.confidence_interval.high) < 0.05 * w + 1e-9,
          (n, lo, hi, res.confidence_interval))
# 2. exact permutation p == scipy exact permutation test
for _ in range(60):
    na, nb = r.randint(2, 8), r.randint(2, 8)
    a = [round(r.gauss(0, 1), 2) for _ in range(na)]; b = [round(r.gauss(0.5, 1), 2) for _ in range(nb)]
    p = h.permutation_p(a, b)
    rp = stats.permutation_test((a, b), lambda x, y: abs(np.mean(x) - np.mean(y)), permutation_type="independent",
                                alternative="greater", n_resamples=np.inf).pvalue
    check("perm_exact", abs(p - rp) < 1e-9, (a, b, p, rp))
# 3. Monte Carlo permutation p close to scipy exact-ish/MC for bigger groups
for _ in range(15):
    a = [r.gauss(0, 1) for _ in range(25)]; b = [r.gauss(0.6, 1) for _ in range(25)]
    p = h.permutation_p(a, b, random.Random(r.random()))
    rp = stats.permutation_test((a, b), lambda x, y: abs(np.mean(x) - np.mean(y)), permutation_type="independent",
                                alternative="greater", n_resamples=20000, random_state=1).pvalue
    check("perm_mc", abs(p - rp) < 0.02 + 0.1 * rp, (p, rp))
# 4. coverage of the 95% range (how often it contains the true mean)
for n in (10, 20, 50):
    hits = 0; trials = 400; rr = random.Random(n)
    for _ in range(trials):
        xs = [rr.gauss(0, 1) for _ in range(n)]
        lo, hi = h.average_range(xs, 0.95, random.Random(rr.random()), resamples=2000)
        hits += lo <= 0 <= hi
    print(f"coverage n={n}: {hits/trials:.3f}")
    check(f"coverage_{n}", hits / trials > (0.86 if n == 10 else 0.90))
# 5. false alarm rate of the permutation test ~5%
fa = 0; rr = random.Random(9)
for _ in range(300):
    a = [rr.gauss(0, 1) for _ in range(15)]; b = [rr.gauss(0, 1) for _ in range(15)]
    fa += h.permutation_p(a, b, random.Random(rr.random()), resamples=2000) < 0.05
print(f"false alarm rate: {fa/300:.3f}")
check("false_alarm", fa / 300 < 0.09)
# 6. edge cases
check("identical", h.permutation_p([3, 3, 3], [3, 3]) == 1.0)
try: h.average_range([1.0]); check("one_try", False)
except ValueError: check("one_try", True)
def write(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline=""); f.write(text); f.close(); return f.name
check("aliases", h.read_scores(write("Policy,Reward\na,1.5\n\nb,2\n")) == {"a": [1.5], "b": [2.0]})
for bad in ["brain,score\na,fast\n", "brain,score\na,nan\n", "brain,result\na,1\n", "", "brain,score\n"]:
    try: h.read_scores(write(bad)); check("bad_csv", False, bad)
    except ValueError: check("bad_csv", True)
def run(*a):
    p = subprocess.run([sys.executable, os.path.join(ROOT, "howsure.py"), *a], capture_output=True, text=True); return p.returncode, p.stdout + p.stderr
c, o = run("scores", os.path.join(ROOT, "example_scores.csv")); check("cli", c == 0 and "A is better" in o, o)
c2, o2 = run("scores", os.path.join(ROOT, "example_scores.csv")); check("repeatable", o == o2)
c, o = run("scores", write("brain,score\nx,1\ny,2\ny,3\n")); check("cli_one_try", c == 0 and "need 2+ tries" in o and "Traceback" not in o, o)
c, o = run("scores", write("score\n1\n2\n3\n")); check("cli_no_brain", c == 0 and "all" in o, o)
c, o = run("scores", "missing.csv"); check("cli_missing", c == 2 and "Traceback" not in o, o)
c, o = run("--confidence", "0.9", "scores", os.path.join(ROOT, "example_scores.csv")); check("cli_conf", c == 0 and "90% confidence" in o, o)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
