"""Checks for the tasks command. Run: python tests/test_tasks.py   (needs scipy)"""
import io, itertools, os, random, subprocess, sys, tempfile
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import howsure as h
from scipy import special, stats

rng = random.Random(5)

# the incomplete beta function and the t cut-off agree with scipy
for _ in range(400):
    a, b, x = rng.uniform(0.3, 40), rng.uniform(0.3, 40), rng.random()
    assert abs(h.beta_inc(a, b, x) - special.betainc(a, b, x)) < 1e-9, (a, b, x)
for freedom in (1, 2, 3, 4, 9, 29, 41, 200):
    for confidence in (0.9, 0.95, 0.99):
        assert abs(h.t_cutoff(freedom, confidence) - stats.t.ppf(1 - (1 - confidence) / 2, freedom)) < 1e-6, (freedom, confidence)

# the range across tasks is the usual t range, kept inside 0 to 1
for _ in range(200):
    rates = [rng.random() for _ in range(rng.randint(2, 40))]
    average, low, high = h.tasks_range(rates, 0.95)
    lo, hi = stats.t.interval(0.95, len(rates) - 1, loc=sum(rates) / len(rates), scale=stats.sem(rates))
    assert abs(average - sum(rates) / len(rates)) < 1e-12 and abs(low - max(0, lo)) < 1e-7 and abs(high - min(1, hi)) < 1e-7
assert h.tasks_range([1.0, 1.0, 1.0])[1:] == (1.0, 1.0)
try:
    h.tasks_range([0.5]); raise SystemExit("one task should be refused")
except ValueError:
    pass

# the sign-flip test matches counting every sign choice by hand
def brute(diffs):
    moved = [d for d in diffs if d]
    if not moved:
        return 1.0
    seen = abs(sum(moved))
    hits = sum(abs(sum(s * abs(d) for s, d in zip(signs, moved))) >= seen for signs in itertools.product((1, -1), repeat=len(moved)))
    return hits / 2 ** len(moved)
for _ in range(300):
    diffs = [rng.randint(-10, 10) for _ in range(rng.randint(1, 12))]
    assert abs(h.signflip_p(diffs) - brute(diffs)) < 1e-12, diffs
assert h.signflip_p([0, 0, 0]) == 1.0 and h.signflip_p([]) == 1.0
assert h.signflip_p([3] * 10) == 2 / 2 ** 10
# with one try per task it is the exact McNemar test
for _ in range(200):
    a, b = rng.randint(0, 15), rng.randint(0, 15)
    assert abs(h.signflip_p([1] * a + [-1] * b + [0] * 5) - h.matched_luck(a, b)) < 1e-12
# big inputs stay exact and fast: 60 tasks with 50 episodes each
big = [rng.randint(-50, 50) for _ in range(60)]
assert 0 <= h.signflip_p(big) <= 1

# two equally good policies are called CLEAR about as often as the confidence allows
calls = 0
for _ in range(600):
    rates = [rng.betavariate(0.6, 0.6) for _ in range(20)]
    a = [sum(rng.random() < r for _ in range(10)) for r in rates]
    b = [sum(rng.random() < r for _ in range(10)) for r in rates]
    calls += h.signflip_p([x - y for x, y in zip(a, b)]) < 0.05
assert calls / 600 < 0.08, calls / 600

def run(text, *extra):
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as f:
        f.write(text)
    done = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "howsure.py"), "tasks", f.name, *extra], capture_output=True, text=True)
    os.unlink(f.name)
    return done

# the example file: one try per task, so one range and no pooled line
done = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "howsure.py"), "tasks", os.path.join(os.path.dirname(HERE), "example_tasks.csv")], capture_output=True, text=True)
out = done.stdout
assert done.returncode == 0 and "42 tasks, 3 policies" in out and "Every task was tried once" in out and "Pooling every episode" not in out
assert "policy_a  27 of 42 = 64.3%" in out and "0 of 2 gaps are clear." in out

# repeats per task: both ranges, the pooled line, groups, and a verdict that flips
table = "robot,task,model,passed,rollouts\n"
a = [9, 0, 10, 1, 8, 0, 10, 2, 9, 1]
b = [1, 8, 2, 9, 0, 7, 1, 9, 0, 8]
c = [0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
for i in range(10):
    for name, col in (("A", a), ("B", b), ("C", c)):
        table += f"{'arm1' if i < 6 else 'arm2'},t{i},{name},{col[i]},10\n"
out = run(table).stdout
assert "on these exact tasks:" in out and "on tasks like these:" in out and "By group (successes of tries)" in out
assert "A vs B: 5 points apart   CAN'T TELL" in out and "B vs C: 43 points apart   CLEAR" in out and "1 of 2 gaps is clear." in out
assert "arm1       6" in out and "arm2       4" in out
out = run(table, "--all-pairs").stdout
assert "every pair" in out and "A vs C" in out and "of 3 gaps" in out
# pooled and by-task can disagree, and the output says so
flip = "task,policy,successes,tries\n" + "".join(f"t{i},A,{x},10\nt{i},B,{y},10\n" for i, (x, y) in enumerate([(10, 0), (10, 0), (4, 5), (5, 5), (5, 6), (4, 5), (5, 5), (5, 5)]))
out = run(flip).stdout
assert "CAN'T TELL" in out and "It gives the other verdict here." in out

# semicolons, other column names, uneven tries, a task one policy skipped
out = run("Task;Method;Success;Trials\nx;A;3;4\nx;B;5;10\ny;A;1;2\ny;B;2;10\nz;A;1;1\n").stdout
assert "2 tasks, 2 policies" in out and "1 task was left out" in out
# one policy only
out = run("task,policy,successes,tries\na,P,3,5\nb,P,5,5\nc,P,1,5\n").stdout
assert "3 tasks, 1 policy" in out and "Which gaps" not in out

# bad input is refused with one plain sentence
for bad, word in [("task,policy,successes\na,P,1\n", "no column for tries"), ("task,policy,successes,tries\na,P,6,5\n", "line 2"),
                  ("task,policy,successes,tries\na,P,x,5\n", "whole numbers"), ("task,policy,successes,tries\na,P,1,5\na,P,2,5\n", "already has a row"),
                  ("task,policy,successes,tries\na,P,1,5\n", "at least 2 tasks"), ("task,policy,successes,tries\n", "no rows")]:
    done = run(bad)
    assert done.returncode == 2 and word in done.stderr and "Traceback" not in done.stderr, (bad, done.stderr)

print("All tasks checks passed.")
