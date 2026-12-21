"""
10 tasks x 50 episodes is not 500 tries. Run: python3 tests/sim_task_intervals.py   (needs numpy and scipy)

Every task gets its own true success rate. One evaluation runs each task a fixed number of episodes.
We make a 95% range four ways and count how often each one holds the true average over tasks:

  pooled               Wilson range on all episodes pooled, as if they were separate tries
  stratified bootstrap resample episodes inside each task, keep the same tasks (the rliable way)
  bootstrap over tasks resample whole tasks
  t over task means    one rate per task, then a t range across the tasks

The first two answer "how sure am I on these tasks". The last two answer "how sure am I on tasks like these".
"""
import numpy as np
from scipy import stats

rng = np.random.default_rng(7)
EVALS, DRAWS, Z = 4000, 1000, 1.959964
SHAPES = [("about equally hard", 50, 50), ("spread evenly, 0 to 100%", 1, 1), ("mostly very easy or very hard", 0.3, 0.3)]


def held(low, high, truth=0.5):
    return 100 * np.mean((low <= truth) & (truth <= high))


def one_setting(tasks, episodes, a, b):
    rates = rng.beta(a, b, size=(EVALS, tasks))
    passed = rng.binomial(episodes, rates)
    per_task = passed / episodes
    # pooled Wilson
    k, n = passed.sum(axis=1), tasks * episodes
    p = k / n
    d = 1 + Z * Z / n
    centre, half = (p + Z * Z / (2 * n)) / d, Z * np.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    pooled = held(centre - half, centre + half)
    # t range over the task means
    mean, sd = per_task.mean(axis=1), per_task.std(axis=1, ddof=1)
    t = stats.t.ppf(0.975, tasks - 1) * sd / np.sqrt(tasks)
    t_over_tasks, t_width = held(mean - t, mean + t), 100 * np.mean(2 * t)
    # the two bootstraps
    strat_lo, strat_hi, task_lo, task_hi = (np.empty(EVALS) for _ in range(4))
    for i in range(EVALS):
        inside = rng.binomial(episodes, per_task[i], size=(DRAWS, tasks)).mean(axis=1) / episodes
        strat_lo[i], strat_hi[i] = np.percentile(inside, [2.5, 97.5])
        whole = per_task[i][rng.integers(0, tasks, size=(DRAWS, tasks))].mean(axis=1)
        task_lo[i], task_hi[i] = np.percentile(whole, [2.5, 97.5])
    return pooled, held(strat_lo, strat_hi), held(task_lo, task_hi), t_over_tasks, 100 * np.mean(2 * half), t_width


if __name__ == "__main__":
    for tasks, episodes in [(10, 50), (10, 10), (5, 50)]:
        print(f"\n{tasks} tasks x {episodes} episodes: how often each 95% range holds the true average over tasks")
        print(f"{'tasks are':<32}{'pooled':>9}{'stratified':>12}{'over tasks':>12}{'t over tasks':>14}{'pooled width':>14}{'t width':>9}")
        for name, a, b in SHAPES:
            r = one_setting(tasks, episodes, a, b)
            print(f"{name:<32}{r[0]:>8.0f}%{r[1]:>11.0f}%{r[2]:>11.0f}%{r[3]:>13.0f}%{r[4]:>10.0f} pts{r[5]:>5.0f} pts")
