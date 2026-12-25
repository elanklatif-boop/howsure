import sys, random, subprocess, os, csv, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder that holds howsure.py
sys.path.insert(0, ROOT)
import howsure as h
from statsmodels.stats.proportion import proportion_confint
from scipy.stats import fisher_exact, binom

ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond: ok += 1
    else:
        fail += 1; print("FAIL", name, detail)

# 1. Wilson range vs statsmodels, many cases incl. 0/n and n/n, several confidence levels
random.seed(0)
for _ in range(400):
    n = random.randint(1, 500); s = random.randint(0, n); c = random.choice([0.8, 0.9, 0.95, 0.99])
    lo, hi = h.success_range(s, n, c)
    rlo, rhi = proportion_confint(s, n, alpha=1-c, method="wilson")
    check("wilson", abs(lo-rlo) < 1e-9 and abs(hi-rhi) < 1e-9, (s, n, c, lo, rlo, hi, rhi))

# 2. Fisher two-sided vs scipy
for _ in range(400):
    an = random.randint(1, 60); bn = random.randint(1, 60)
    a = random.randint(0, an); b = random.randint(0, bn)
    p = h.fisher_two_sided(a, an, b, bn)
    rp = fisher_exact([[a, an-a], [b, bn-b]], alternative="two-sided").pvalue
    check("fisher", abs(p-rp) < 1e-9, (a, an, b, bn, p, rp))

# 3. need: answer n must satisfy the rule, and n-1 must not
for target in [0.8, 0.9, 0.95, 0.99]:
    for f in [0, 1, 2, 3]:
        for c in [0.9, 0.95]:
            n = h.tries_needed(target, f, c)
            check("need_ok", binom.cdf(f, n, 1-target) <= 1-c + 1e-12, (target, f, c, n))
            check("need_min", n-1 < f+1 or binom.cdf(f, n-1, 1-target) > 1-c, (target, f, c, n))

# 4. bad inputs rejected
for args in [(5, 3), (-1, 3), (1, 0)]:
    try: h.success_range(*args); check("bad_range", False, args)
    except ValueError: check("bad_range", True)
for t in [0, 1, 1.5]:
    try: h.tries_needed(t); check("bad_need", False, t)
    except ValueError: check("bad_need", True)

# 5. CSV reading: Excel BOM, other column names, yes/no words, blank rows, bad value, missing column
def write(text, enc="utf-8"):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding=enc, newline="")
    f.write(text); f.close(); return f.name
p = write("Policy,Result,First_Failure\npi0,yes,\npi0,no,dropped\n\nact,FAIL,missed_grasp\n", "utf-8-sig")
runs = h.read_runs(p)
check("csv_bom_names", runs == [("pi0", True, ""), ("pi0", False, "dropped"), ("act", False, "missed_grasp")], runs)
p = write("success\n1\n0\n1\n")
check("csv_no_brain", h.read_runs(p) == [("all", True, ""), ("all", False, ""), ("all", True, "")])
for bad in ["brain,success\na,maybe\n", "brain,score\na,1\n", "", "brain,success\n"]:
    try: h.read_runs(write(bad)); check("csv_bad", False, bad)
    except ValueError: check("csv_bad", True)

# 6. Command line end to end
def run(*a):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "howsure.py"), *a], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr
code, out = run("range", "17", "20"); check("cli_range", code == 0 and "64% and 94.8%" in out, out)
code, out = run("range", "20", "20"); check("cli_range_all", code == 0 and "No failures seen" in out, out)
code, out = run("need", "0.95"); check("cli_need", code == 0 and "59 tries" in out, out)
code, out = run("--confidence", "0.9", "need", "0.95"); check("cli_conf", code == 0 and "45 tries" in out, out)
code, out = run("compare", "16", "20", "8", "20"); check("cli_compare", code == 0 and "A is better" in out, out)
code, out = run("compare", "8", "20", "16", "20"); check("cli_compare_b", code == 0 and "B is better" in out, out)
code, out = run("report", os.path.join(ROOT, "example_runs.csv")); check("cli_report", code == 0 and "0.096" in out and "missed_grasp" in out, out)
code, out = run("report", "nope.csv"); check("cli_missing_file", code == 2 and "No such file" in out and "Traceback" not in out, out)
code, out = run("range", "30", "20"); check("cli_bad", code == 2 and "Traceback" not in out, out)
p = write("brain,success,reason\nx,1,\nx,1,\n")
code, out = run("report", p); check("cli_report_no_fail", code == 0 and "No failures" in out, out)

# 7. get_atlas on a mock file in the real format
import json
mock = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
rows = [{"episode_index": 1, "policy": "pi0", "armnet_verdict": "successful", "our_task_outcome": "failure", "steps": [{"outcome": "failure", "failure_type": "dropped"}]},
        {"episode_index": 2, "policy": "pi0", "armnet_verdict": "failure", "steps": [{"outcome": "success"}, {"outcome": "failure", "failure_type": "near_miss"}]},
        {"episode_index": 3, "policy": "act", "armnet_verdict": "failure", "steps": []}]
mock.write("\n".join(json.dumps(r) for r in rows)); mock.close()
outp = mock.name + ".csv"
r = subprocess.run([sys.executable, os.path.join(ROOT, "get_atlas.py"), "--input", mock.name, "--output", outp], capture_output=True, text=True)
got = list(csv.reader(open(outp)))
check("atlas", got == [["brain","success","reason","episode"], ["pi0","1","","1"], ["pi0","0","near_miss","2"], ["act","0","(not labeled)","3"]], got)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
