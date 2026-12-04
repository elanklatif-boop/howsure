"""Odd inputs must get a short message, never a traceback or a nonsense number. Run: python3 test_edges.py [path to howsure.py]"""
import importlib.util, os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the folder that holds howsure.py
H = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "howsure.py")
spec = importlib.util.spec_from_file_location("hs", H); hs = importlib.util.module_from_spec(spec); spec.loader.exec_module(hs)
checks = 0
def ok(c, m):
    global checks; checks += 1
    if not c: print("FAIL:", m); sys.exit(1)
def run(*a):
    r = subprocess.run([sys.executable, H, *a], capture_output=True, text=True); return r.returncode, r.stdout, r.stderr
d = tempfile.mkdtemp()
def f(name, text):
    p = os.path.join(d, name); open(p, "w").write(text); return p
two = f("r.csv", "brain,success\na,1\na,1\n")
bad = [  # (args, words the message must contain)
    (["range", "25", "20"], "0 <= successes <= tries"), (["range", "0", "0"], "tries > 0"), (["range", "-1", "20"], "0 <= successes"),
    (["need", "1.0"], "between 0 and 1"), (["need", "0"], "between 0 and 1"), (["need", "1.5"], "between 0 and 1"),
    (["need", "0.95", "--failures", "-1"], "can't be negative"),
    (["compare", "5", "0", "3", "10"], "A: need 0 <= successes <= tries"), (["compare", "5", "10", "3", "0"], "B: need"),
    (["compare", "25", "20", "3", "10"], "A: need"), (["compare", "5", "10", "-3", "10"], "B: need"),
    (["--confidence", "1.0", "range", "17", "20"], "--confidence must be between 0 and 1"),
    (["--confidence", "0", "range", "17", "20"], "--confidence must be between 0 and 1"),
    (["--confidence", "95", "range", "17", "20"], "Did you mean 0.95?"), (["--confidence", "-0.5", "need", "0.9"], "--confidence must be"),
    (["plan", "--target", "0.9", "--failures", "-2", "--out", os.path.join(d, "x.csv")], "can't be negative"),
    (["plan", "--target", "1", "--out", os.path.join(d, "x.csv")], "between 0 and 1"),
    (["report", two, "--target", "1.0"], "--target must be between 0 and 1"), (["report", two, "--target", "0"], "--target must be"),
    (["report", f("empty.csv", "brain,success\n")], "no tries"), (["report", f("nocol.csv", "brain,score\na,1\n")], "needs a column"),
    (["report", f("badval.csv", "brain,success\na,maybe\n")], "not a success value"), (["report", os.path.join(d, "missing.csv")], "No such file"),
    (["scores", f("badscore.csv", "brain,score\na,abc\n")], "not a number"), (["scores", f("nan.csv", "brain,score\na,nan\n")], "not a usable number"),
    (["lerobot", two], "not valid JSON"), (["lerobot", os.path.join(d, "nope")], "does not exist"),
]
for args, needle in bad:
    c, o, e = run(*args)
    ok(c != 0 and needle in e and "Traceback" not in e and "Traceback" not in o, f"{args} -> {(o + e)[-220:]}")
good = [(["range", "0", "5"], "0 of 5 = 0%"), (["range", "5", "5"], "No failures seen"), (["compare", "0", "10", "0", "10"], "1.000"),
        (["compare", "10", "10", "10", "10"], "1.000"), (["compare", "10", "10", "0", "10"], "A is really better"),
        (["need", "0.5"], "you need 5 tries"), (["--confidence", "0.99", "need", "0.9"], "you need 44 tries"),
        (["scores", f("one.csv", "brain,score\na,1\n")], "need 2+ tries"), (["report", two], "2 of 2")]
for args, needle in good:
    c, o, e = run(*args)
    ok(c == 0 and needle in o and "Traceback" not in e, f"{args} -> {(o + e)[-220:]}")
c, o, e = run("need", "0.999999")
ok(c == 0 and "at least 99.9999% success" in o and "100% success" not in o, "a 99.9999% target is not shown as 100%")
ok(hs.pct(0.85) == "85%" and hs.pct(0.948) == "94.8%" and hs.pct(1.0) == "100%" and hs.pct(0.0) == "0%" and hs.pct(0.5961) == "59.6%", "pct unchanged for ordinary values")
ok(hs.pct(0.99999) == "99.999%" and hs.pct(0.9996) == "99.96%" and hs.pct(0.0003) == "0.03%" and hs.pct(0.333) == "33.3%" and hs.pct(0.05) == "5%", "pct at the edges")
print(f"All {checks} edge checks passed on {os.path.basename(H)}.")
