"""
40 different tasks once each, or 10 tasks four times each? Run: python3 sim_tasks_vs_repeats.py

Each task gets its own true success rate. A test design picks some tasks and runs each a few times.
The score is the share of episodes that succeed. We check how far that score typically lands from the
true average over all tasks, and how often the usual 95% range (Wilson) on the pooled score holds it.
"""
import numpy as np

rng = np.random.default_rng(1)
RUNS = 40000
Z = 1.959964


def wilson(k, n):
    p = k / n
    d = 1 + Z * Z / n
    centre = (p + Z * Z / (2 * n)) / d
    half = Z * np.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return centre - half, centre + half


SHAPES = [("tasks about equally hard", 50, 50), ("difficulty spread evenly", 1, 1),
          ("tasks mostly very easy or very hard", 0.3, 0.3), ("mostly easy, a few hard (average 75%)", 1.5, 0.5)]
DESIGNS = [(40, 1), (10, 4), (20, 2)]

print(f"{'what the tasks are like':<40}" + "".join(f"{f'{t} tasks x {r}':>26}" for t, r in DESIGNS))
for name, a, b in SHAPES:
    truth = a / (a + b)
    cells = []
    for tasks, repeats in DESIGNS:
        rates = rng.beta(a, b, size=(RUNS, tasks))
        passed = rng.binomial(repeats, rates).sum(axis=1)
        n = tasks * repeats
        low, high = wilson(passed, n)
        error = 100 * np.sqrt(np.mean((passed / n - truth) ** 2))
        held = 100 * np.mean((low <= truth) & (truth <= high))
        cells.append(f"{error:.1f} pts off, {held:.0f}% held")
    print(f"{name:<40}" + "".join(f"{c:>26}" for c in cells))
