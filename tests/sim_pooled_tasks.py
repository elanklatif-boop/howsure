"""
10 tasks of 10 episodes is not 100 tries. Run: python3 sim_pooled_tasks.py

Each task gets its own true success rate. We run every task for a few episodes, pool all the episodes,
put the usual 95% range on the pooled success rate, and count how often that range holds the true
average over tasks. Then the same for a range that counts each task once (the mean of the per-task
rates, with a t cut-off). This is the reason `howsure lerobot` warns when the tasks clearly differ.
Not part of run_all.py: it is a demonstration, not a check.
"""
import importlib.util, math, os, random
from scipy.stats import t as student_t

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("howsure", os.path.join(ROOT, "howsure.py"))
hs = importlib.util.module_from_spec(spec); spec.loader.exec_module(hs)

SHAPES = [("all tasks about equally hard", 50, 50), ("difficulty spread evenly from 0% to 100%", 1, 1), ("tasks mostly very easy or very hard", 0.3, 0.3)]
RUNS = 4000
rng = random.Random(0)

def once(a, b, tasks, episodes):
    counts = [(sum(rng.random() < p for _ in range(episodes)), episodes) for p in (rng.betavariate(a, b) for _ in range(tasks))]
    truth = a / (a + b)
    lo, hi = hs.success_range(sum(s for s, _ in counts), tasks * episodes)
    rates = [s / n for s, n in counts]
    avg = sum(rates) / tasks
    sd = math.sqrt(sum((r - avg) ** 2 for r in rates) / (tasks - 1))
    half = student_t.ppf(0.975, tasks - 1) * sd / math.sqrt(tasks)
    return lo <= truth <= hi, avg - half <= truth <= avg + half

print(f"How often a 95% range holds the true average over tasks ({RUNS} simulated evals each)\n")
print(f"{'tasks x episodes':<18}{'what the tasks are like':<44}{'pooled episodes':>16}{'each task once':>16}")
for tasks, episodes in [(10, 10), (10, 50), (5, 20), (20, 10)]:
    for name, a, b in SHAPES:
        hits = [once(a, b, tasks, episodes) for _ in range(RUNS)]
        pooled = sum(h[0] for h in hits) / RUNS; by_task = sum(h[1] for h in hits) / RUNS
        print(f"{str(tasks) + ' x ' + str(episodes):<18}{name:<44}{pooled:>15.0%} {by_task:>15.0%}")
