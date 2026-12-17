"""Checks that log, check and ship read JSON-lines files (one object per try) the same as CSVs. Run: python3 test_jsonl.py"""
import csv, importlib.util, json, os, random, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOWSURE = os.path.join(ROOT, "howsure.py")
spec = importlib.util.spec_from_file_location("howsure", HOWSURE); hs = importlib.util.module_from_spec(spec); spec.loader.exec_module(hs)

checks = 0
def ok(cond, msg):
    global checks
    checks += 1
    if not cond:
        print("FAIL:", msg); sys.exit(1)

def run(*args, cwd):
    return subprocess.run([sys.executable, HOWSURE, *args], capture_output=True, text=True, cwd=cwd)

random.seed(5)
with tempfile.TemporaryDirectory() as d:
    # the same tries written as CSV and as JSON lines give the same rows
    tries = [(random.random() < 0.7, s, random.choice(["", "dropped", "missed"])) for s in range(30)]
    with open(os.path.join(d, "a.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["success", "seed", "reason"])
        for good, s, r in tries: w.writerow([1 if good else 0, s, "" if good else r])
    with open(os.path.join(d, "a.jsonl"), "w") as f:
        for good, s, r in tries: f.write(json.dumps({"success": good, "seed": s, "reason": "" if good else r, "moves": [1, 2]}) + "\n")
        f.write("\n")  # a blank line at the end is fine
    rc, _ = hs.read_rows(os.path.join(d, "a.csv"))
    rj, cols = hs.read_rows(os.path.join(d, "a.jsonl"))
    ok([r["ok"] for r in rc] == [r["ok"] for r in rj], "same successes from CSV and JSON lines")
    ok([r["cells"]["seed"] for r in rc] == [r["cells"]["seed"] for r in rj], "same seeds")
    ok("moves" not in cols, "lists are left out")
    t1, m1, _ = hs.read_tries(os.path.join(d, "a.csv")); t2, m2, _ = hs.read_tries(os.path.join(d, "a.jsonl"))
    ok(t1 == t2 and m1 == m2 == "seed", "read_tries matches by seed for both")

    # win / loss values, as a game log would have them
    with open(os.path.join(d, "g1.jsonl"), "w") as f:
        for s in range(40): f.write(json.dumps({"seed": s, "result": "win" if s % 10 else "loss"}) + "\n")
    with open(os.path.join(d, "g2.jsonl"), "w") as f:
        for s in range(40): f.write(json.dumps({"seed": s, "result": "win" if s % 2 else "lost"}) + "\n")
    p = run("log", "g1.jsonl", "--name", "old", cwd=d); ok(p.returncode == 0, "log a JSON-lines file: " + p.stderr)
    ok("36 of 40" in p.stdout, "36 wins out of 40 counted: " + p.stdout)
    p = run("log", "g2.jsonl", "--name", "new", cwd=d); ok(p.returncode == 0, "log the second: " + p.stderr)
    p = run("check", cwd=d)
    ok("matched by seed" in p.stdout and "Verdict: WORSE" in p.stdout and p.returncode == 1, "check pairs by seed and says WORSE:\n" + p.stdout)

    # errors say the line
    with open(os.path.join(d, "bad.jsonl"), "w") as f: f.write('{"success": 1}\n{oops\n')
    p = run("log", "bad.jsonl", "--name", "x", cwd=d); ok(p.returncode == 2 and "line 2" in p.stderr, "bad JSON names its line: " + p.stderr)
    with open(os.path.join(d, "nokey.jsonl"), "w") as f: f.write('{"seed": 1, "won_game": true}\n')
    p = run("log", "nokey.jsonl", "--name", "y", cwd=d); ok(p.returncode == 2 and "needs a key called" in p.stderr, "missing success key is explained: " + p.stderr)
    with open(os.path.join(d, "draw.jsonl"), "w") as f: f.write('{"seed": 1, "result": "draw"}\n')
    p = run("log", "draw.jsonl", "--name", "z", cwd=d); ok(p.returncode == 2 and "not a success value" in p.stderr, "a draw is not silently counted: " + p.stderr)

print(f"All {checks} JSON-lines checks passed.")
