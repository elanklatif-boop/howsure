"""
How sure can you be about a robot test result?

    python howsure.py range 17 20                    what 17 out of 20 really tells you
    python howsure.py need 0.95 --failures 1         how many tries to claim 95%
    python howsure.py compare 15 20 9 20             is A (15 of 20) really better than B (9 of 20)?
    python howsure.py compare-plan 0.8 0.5           how many tries each before you could tell 80% from 50%

    python howsure.py plan --target 0.9              make a shuffled checklist to fill in
    python howsure.py test --target 0.9              or be walked through it, one try at a time

    python howsure.py report runs.csv                the whole picture. Columns: brain, success, reason
    python howsure.py scores runs.csv                the same when each try has a number. Columns: brain, score
    python howsure.py tasks results.csv              many tasks. Columns: task, policy, successes, tries
    python howsure.py lerobot run_a run_b            results from lerobot-eval, one run or two
    python howsure.py lebox runs/1 runs/2            results from a LeBox bench
    python howsure.py ship runs.csv --target 0.9     YES, NOT YET or NO, plus a page to print

    python howsure.py log eval_v2.csv --name v2      save each version's test, then
    python howsure.py check                          is the newest one WORSE, BETTER or the same?

If a try failed for more than one reason, put ; between them: missed_grasp; dropped
`check` exits with code 1 on WORSE, so a training script can stop.
Everything uses 95% confidence. Change it with --confidence 0.9. Needs nothing but Python.
"""

import argparse
import csv
import datetime
import functools
import hashlib
import html
import itertools
import json
import math
import os
import random
import shlex
import sys
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from statistics import NormalDist

VERSION = "0.9.3"

BRAIN_COLS = ("brain", "policy", "model")
SUCCESS_COLS = ("success", "result", "outcome")
REASON_COLS = ("reason", "first_failure", "failure")
SPOT_COLS = ("spot", "position", "start", "location")
SCORE_COLS = ("score", "reward", "return", "value", "distance", "time")
ORDER_COLS = ("run", "order", "try", "trial")
MATCH_COLS = ("seed", "episode", "placement", "setup", "scene", "case") + SPOT_COLS
TASK_FILE_COLS = {
    "task": ("task", "task_name", "task name"),
    "policy": ("policy", "model", "method", "checkpoint", "name"),
    "successes": ("successes", "success", "passed", "succeeded", "wins"),
    "tries": ("tries", "trials", "rollouts", "episodes", "n"),
    "group": ("group", "robot", "suite", "embodiment"),
}
YES = {"1", "yes", "y", "true", "success", "pass", "ok", "win", "won"}
NO = {"0", "no", "n", "false", "failure", "fail", "loss", "lost"}

SPOT_GROUPS = {
    "training": [f"T{i}" for i in range(1, 10)],
    "between": [f"I{i}" for i in range(1, 5)],
    "outside": [f"E{i}" for i in range(1, 4)],
}
SPOT_GROUPS["all"] = SPOT_GROUPS["training"] + SPOT_GROUPS["between"] + SPOT_GROUPS["outside"]
PLAN_FIELDS = ["run", "brain", "spot", "success", "reason", "notes"]
REASONS = ["missed_grasp", "near_miss", "dropped", "wrong_place", "stuck_or_timeout", "collision", "other"]

HISTORY_FILE = "howsure_history.json"
EXACT_COMPARE_LIMIT = 400  # past this many tries the exact count is slow and the formula is close enough
MIN_TRIES_TO_SETTLE = 10  # a cold robot can ruin the first few tries
DRIFT_MIN_TRIES = 20


# ---------- the maths ----------

def check_counts(successes, tries, who=""):
    if tries <= 0 or not 0 <= successes <= tries:
        raise ValueError(f"{who}need 0 <= successes <= tries and tries > 0" + (f" (got {successes} of {tries})" if who else ""))


def check_target(target):
    if target is not None and not 0 < target < 1:
        raise ValueError("--target must be between 0 and 1, e.g. 0.9")


def z_for(confidence):
    return NormalDist().inv_cdf(0.5 + confidence / 2)


def success_range(successes, tries, confidence=0.95):
    """Wilson range for the true success rate. Unlike the simple formula it still works at 0 of n and n of n."""
    check_counts(successes, tries)
    z = z_for(confidence)
    p = successes / tries
    denom = 1 + z * z / tries
    centre = (p + z * z / (2 * tries)) / denom
    half = z * math.sqrt(p * (1 - p) / tries + z * z / (4 * tries * tries)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def binom_cdf(k, n, q):
    """Chance of k or fewer events in n tries, each with chance q."""
    if k >= n:
        return 1.0
    if n <= 1000:
        return sum(math.comb(n, i) * q**i * (1 - q) ** (n - i) for i in range(k + 1))
    if q <= 0 or q >= 1:
        return 1.0 if q <= 0 else 0.0
    if k > n / 2:  # fewer terms from the other end
        return max(0.0, 1 - binom_cdf(n - k - 1, n, 1 - q))
    return lower_tail(k, n, q)


def lower_tail(k, n, q):
    """binom_cdf with logs, for big n. Tiny answers stay tiny instead of rounding to 0."""
    step = math.log(q) - math.log(1 - q)
    logs = [n * math.log(1 - q)]
    for i in range(k):
        logs.append(logs[-1] + (math.log((n - i) / (i + 1)) + step))
    top = max(logs)
    return min(1.0, math.exp(top) * math.fsum(math.exp(v - top) for v in logs))


def tries_needed(target, failures=0, confidence=0.95, limit=1_000_000, start=0):
    """Fewest tries where at most `failures` failures proves the true rate is at least `target`."""
    if not 0 < target < 1:
        raise ValueError("target must be between 0 and 1, e.g. 0.95")
    if failures < 0:
        raise ValueError("--failures can't be negative")
    if failures == 0:
        return math.ceil(math.log(1 - confidence) / math.log(target))
    for n in range(max(failures + 1, start), limit + 1):
        if can_claim(failures, n, target, confidence):
            return n
    raise ValueError("needs more than a million tries; lower the target")


def can_claim(failures, tries, target, confidence):
    """Would this few failures be unlikely if the robot were only at the target?"""
    return binom_cdf(failures, tries, 1 - target) <= 1 - confidence


def at_least(successes, tries, confidence=0.95):
    """The true rate is at least this (Clopper-Pearson, one-sided). The highest target can_claim says yes to."""
    check_counts(successes, tries)
    if successes == 0:
        return 0.0
    lo, hi = 0.0, 1.0  # failure rates
    for _ in range(60):
        mid = (lo + hi) / 2
        if binom_cdf(tries - successes, tries, mid) <= 1 - confidence:
            hi = mid
        else:
            lo = mid
    return 1 - hi


def at_most(successes, tries, confidence=0.95):
    return 1 - at_least(tries - successes, tries, confidence)


def judge(successes, tries, target, confidence=0.95):
    """YES: above the target even if unlucky. NO: below it even if lucky. Otherwise NOT YET."""
    if can_claim(tries - successes, tries, target, confidence):
        return "YES"
    return "NO" if binom_cdf(successes, tries, target) <= 1 - confidence else "NOT YET"


def settled_any_time(successes, failures, target, confidence=0.95):
    """
    "YES", "NO" or None, safe to check after every try. Peeking at `judge` until it says YES gives too
    many lucky YESes. Here a robot that isn't above the target has under a 1 - confidence chance of EVER
    getting a YES (Ville's inequality). The price is more tries: 43 clean ones for 90%, not 29.
    """
    n = successes + failures
    if n == 0:
        return None
    bar = math.log(1 / (1 - confidence))
    at_target = successes * math.log(target) + failures * math.log(1 - target)
    area = math.lgamma(successes + 1) + math.lgamma(failures + 1) - math.lgamma(n + 2)
    tail = lower_tail if n + 1 > 1000 and successes < (n + 1) * target else binom_cdf
    above = tail(successes, n + 1, target)  # share of the evidence that sits above the target
    below = 1 - above
    if above > 0 and area + math.log(above) - math.log(1 - target) - at_target >= bar:
        return "YES"
    if below > 0 and area + math.log(below) - math.log(target) - at_target >= bar:
        return "NO"
    return None


def early_stop_confidence(confidence):
    """`test` can end early or at the end of the plan. Two ways to be wrong, so stopping early gets a stricter bar."""
    return 1 - (1 - confidence) / 5


def early_verdict(successes, tries, target, confidence):
    if tries < MIN_TRIES_TO_SETTLE:
        return None
    return settled_any_time(successes, tries - successes, target, confidence)


def fisher_two_sided(a_succ, a_tries, b_succ, b_tries):
    """Fisher's exact test: how often a gap this big shows up if A and B are equally good."""
    total = a_succ + b_succ
    lowest = max(0, total - b_tries)
    everything = math.comb(a_tries + b_tries, total)
    chances = [math.comb(a_tries, x) * math.comb(b_tries, total - x) / everything for x in range(lowest, min(a_tries, total) + 1)]
    seen = chances[a_succ - lowest]
    return min(1.0, sum(c for c in chances if c <= seen * (1 + 1e-9)))


def matched_luck(only_a, only_b):
    """Exact McNemar test. Only the episodes where A and B disagree count, and each is a coin flip if they are equal."""
    n = only_a + only_b
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n)


def signflip_p(diffs):
    """How often the total is this lopsided if each task's difference (whole numbers) could as easily go the other way."""
    moved = [abs(d) for d in diffs if d]
    ways = {0: 1}  # total -> how many sign choices give it
    for d in moved:
        step = Counter()
        for total, count in ways.items():
            step[total + d] += count
            step[total - d] += count
        ways = step
    return sum(count for total, count in ways.items() if abs(total) >= abs(sum(diffs))) / 2 ** len(moved)


def gap_range(a_succ, a_tries, b_succ, b_tries, confidence=0.95):
    """(gap, low, high) for A minus B, from the two Wilson ranges (Newcombe)."""
    a, b = a_succ / a_tries, b_succ / b_tries
    a_lo, a_hi = success_range(a_succ, a_tries, confidence)
    b_lo, b_hi = success_range(b_succ, b_tries, confidence)
    gap = a - b
    return gap, gap - math.sqrt((a - a_lo) ** 2 + (b_hi - b) ** 2), gap + math.sqrt((a_hi - a) ** 2 + (b - b_lo) ** 2)


def add_up(values):
    """A plain running total. sum() rounds differently, and the browser version has to get the same digits."""
    total = 0.0
    for v in values:
        total += v
    return total


def fisher_cutoffs(n, alpha):
    """cut[t]: the fewest successes the better brain needs, out of t between them, for a clear gap at n tries each."""
    cut = [n + 1] * (2 * n + 1)  # n + 1 means it never can
    for t in range(2 * n + 1):
        weights = [1.0]  # each split's weight, starting from the most even one
        for x in range((t + 1) // 2, min(n, t)):
            weights.append(weights[-1] * (n - x) * (t - x) / ((x + 1) * (n - t + x + 1)))
        even = t % 2 == 0
        if even:
            weights.pop(0)  # a dead heat isn't a win for either
        total = 2 * add_up(reversed(weights)) + even
        tail = 0.0
        for i in reversed(range(len(weights))):
            tail += weights[i]
            if 2 * tail / total >= alpha:
                break
            cut[t] = t // 2 + 1 + i
    return cut


def binomial_weights(n, p):
    """Chance of each count 0..n, built outwards from the likeliest one so nothing overflows."""
    mode = min(n, int((n + 1) * p))
    odds = p / (1 - p)
    w = [0.0] * (n + 1)
    w[mode] = 1.0
    for k in range(mode, n):
        w[k + 1] = w[k] * (n - k) / (k + 1) * odds
    for k in range(mode, 0, -1):
        w[k - 1] = w[k] * k / (n - k + 1) / odds
    total = add_up(w)
    return [v / total for v in w]


def chance_to_tell(n, better, worse, confidence=0.95):
    """How often n tries each finds the gap, if these are the true rates."""
    cut = fisher_cutoffs(n, 1 - confidence)
    a_chance, b_chance = binomial_weights(n, better), binomial_weights(n, worse)
    return add_up(a_chance[a] * add_up(b_chance[b] for b in range(a) if a >= cut[a + b]) for a in range(1, n + 1))


def round_estimate(n):
    """1,601 -> 1,600. An estimate shouldn't look exact."""
    step = 10 ** max(0, len(str(n)) - 3)
    return (n + step // 2) // step * step


def tries_to_compare(rate_a, rate_b, confidence=0.95, chance=0.8):
    """Fewest tries each to find the gap `chance` of the time. Returns (tries, exact?, chance at that many)."""
    if not (0 < rate_a < 1 and 0 < rate_b < 1):
        raise ValueError("each rate must be between 0 and 1, e.g. 0.8 (use 0.99 for a robot that almost never fails)")
    if not 0.5 <= chance < 1:
        raise ValueError("--chance must be between 0.5 and 1, e.g. 0.8")
    if rate_a == rate_b:
        raise ValueError("the two rates are the same, so no number of tries can tell them apart")
    better, worse = max(rate_a, rate_b), min(rate_a, rate_b)
    gap, mid = better - worse, (better + worse) / 2
    z_a, z_b = z_for(confidence), NormalDist().inv_cdf(chance)
    rough = ((z_a * math.sqrt(2 * mid * (1 - mid)) + z_b * math.sqrt(better * (1 - better) + worse * (1 - worse))) / gap) ** 2
    guess = rough / 4 * (1 + math.sqrt(1 + 4 / (rough * gap))) ** 2  # the usual correction for an exact test
    estimate = round_estimate(math.ceil(guess)), False, chance
    if guess > EXACT_COMPARE_LIMIT:
        return estimate

    @functools.lru_cache(None)
    def power(n):
        return chance_to_tell(n, better, worse, confidence) if n >= 2 else 0.0

    high = max(2, math.ceil(guess))
    while power(high) < chance:
        high = math.ceil(high * 1.25) + 1
        if high > 2 * EXACT_COMPARE_LIMIT:
            return estimate
    low = high // 2
    while low >= 2 and power(low) >= chance:
        high, low = low, low // 2
    while high - low > 1:
        middle = (low + high) // 2
        if power(middle) >= chance:
            high = middle
        else:
            low = middle
    for _ in range(8):  # the chance wobbles from one n to the next, so look just below
        if high > 2 and power(high - 1) >= chance:
            high -= 1
        else:
            break
    return high, True, power(high)


def chance_to_pass(tries, failures, true_rate):
    return binom_cdf(failures, tries, 1 - true_rate)


def easier_plan(target, rate, confidence, want=0.8, most=5):
    """Shortest plan with 1 to `most` failures that a robot at `rate` passes `want` of the time, or None."""
    tries = tries_needed(target, 0, confidence)
    if tries > 1000:
        return None
    for failures in range(1, most + 1):
        tries = tries_needed(target, failures, confidence, start=tries)
        if chance_to_pass(tries, failures, rate) >= want:
            return tries, failures
    return None


def mean(xs):
    return sum(xs) / len(xs)


def percentile(sorted_xs, q):
    pos = q * (len(sorted_xs) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def middle_part(values, confidence):
    values = sorted(values)
    alpha = 1 - confidence
    return percentile(values, alpha / 2), percentile(values, 1 - alpha / 2)


def redraw(xs, rng):
    return mean([rng.choice(xs) for _ in xs])


def average_range(xs, confidence=0.95, rng=None, resamples=10_000):
    """Bootstrap range for the true average. Too narrow under about 10 tries."""
    if len(xs) < 2:
        raise ValueError("need at least 2 tries to give a range")
    rng = rng or random.Random(0)
    return middle_part([redraw(xs, rng) for _ in range(resamples)], confidence)


def difference_range(a, b, confidence=0.95, rng=None, resamples=10_000):
    rng = rng or random.Random(0)
    return middle_part([redraw(a, rng) - redraw(b, rng) for _ in range(resamples)], confidence)


def permutation_p(a, b, rng=None, resamples=10_000, exact_limit=100_000):
    """How often shuffling who got which score gives a gap this big. Tries every shuffle when there are few enough."""
    pooled, total = a + b, sum(a + b)
    seen = abs(mean(a) - mean(b))
    seen -= 1e-9 * max(1.0, seen)

    def as_big(a_sum):
        return abs(a_sum / len(a) - (total - a_sum) / len(b)) >= seen

    if math.comb(len(pooled), len(a)) <= exact_limit:
        return mean([as_big(sum(pick)) for pick in itertools.combinations(pooled, len(a))])
    rng = rng or random.Random(0)
    return (sum(as_big(sum(rng.sample(pooled, len(a)))) for _ in range(resamples)) + 1) / (resamples + 1)


def smallest_p(na, nb):
    """The smallest p these sizes can give: every A above every B."""
    return (2 if na == nb else 1) / math.comb(na + nb, na)


def tries_each_to_settle(confidence):
    return next(n for n in itertools.count(2) if smallest_p(n, n) < 1 - confidence)


def tasks_clearly_differ(counts, confidence=0.95):
    """
    counts: (successes, tries) per task. If two tasks' ranges don't overlap, returns (top of the weakest,
    bottom of the strongest), else None. The bar gets stricter with more tasks so luck doesn't trip it.
    """
    if len(counts) < 2:
        return None
    ranges = [success_range(s, n, 1 - (1 - confidence) / len(counts)) for s, n in counts]
    weakest, strongest = min(hi for _, hi in ranges), max(lo for lo, _ in ranges)
    return (weakest, strongest) if weakest < strongest else None


def beta_inc(a, b, x):
    """Regularized incomplete beta function, by continued fraction."""
    if x <= 0 or x >= 1:
        return 0.0 if x <= 0 else 1.0
    if x > (a + 1) / (a + b + 2):  # converges faster from the other side
        return 1 - beta_inc(b, a, 1 - x)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))

    def not_zero(v):
        return v if abs(v) > 1e-300 else 1e-300

    c, d = 1.0, 1 / not_zero(1 - (a + b) * x / (a + 1))
    total = d
    for m in range(1, 500):
        for top in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)), -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 / not_zero(1 + top * d)
            c = not_zero(1 + top / c)
            total *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return front * total / a


def t_cutoff(freedom, confidence=0.95):
    """Student's t: how many standard errors wide a range must be when it comes from only a few numbers."""
    low, high = 0.0, 1e6
    for _ in range(200):
        mid = (low + high) / 2
        if beta_inc(freedom / 2, 0.5, freedom / (freedom + mid * mid)) > 1 - confidence:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def tasks_range(rates, confidence=0.95):
    """(average, low, high) for tasks LIKE these. Each task counts once: more episodes of one task say nothing about others."""
    n = len(rates)
    if n < 2:
        raise ValueError("need at least 2 tasks to say anything about tasks like these")
    average = mean(rates)
    spread = math.sqrt(sum((r - average) ** 2 for r in rates) / (n - 1))
    half = t_cutoff(n - 1, confidence) * spread / math.sqrt(n)
    return average, max(0.0, average - half), min(1.0, average + half)


# ---------- turning numbers into words ----------

def run_as():
    """What this person types to start howsure, for the hints it prints."""
    if os.path.basename(sys.argv[0] or "").lower() in ("howsure", "howsure.exe"):
        return "howsure"
    spec = getattr(sys.modules.get("__main__"), "__spec__", None)
    return "python -m howsure" if spec is not None and spec.name == "howsure" else "python howsure.py"


def fixed_up(value, decimals):
    """Round a half up like people do: 56.25 -> 56.3. The nudge covers numbers stored a hair too small."""
    return str(Decimal(value + 1e-9).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP))


def trim(text):
    return text.rstrip("0").rstrip(".")


def pct(x):
    """0.85 -> 85%. 99.9999% never becomes 100%, and 0.0001% never becomes 0%."""
    for decimals in range(1, 7):
        text = trim(fixed_up(100 * x, decimals))
        if not (text == "100" and x < 1 or text == "0" and x > 0):
            break
    return text + "%"


def pct_floor(x, keep_at_least=None):
    """Round a lower bound down, with more decimals if that would drop it under a target it really clears."""
    for scale in (10, 100, 1000, 10000):
        shown = math.floor(x * 100 * scale + 1e-9) / scale
        if keep_at_least is None or x < keep_at_least or shown >= keep_at_least * 100 - 1e-12:
            break
    return trim(f"{shown:.{len(str(scale)) - 1}f}") + "%"


def pct_ceil(x, keep_at_most=None):
    """Round an upper bound up, for the same reason."""
    for scale in (10, 100, 1000, 10000):
        shown = math.ceil(x * 100 * scale - 1e-9) / scale
        if keep_at_most is None or x > keep_at_most or shown <= keep_at_most * 100 + 1e-12:
            break
    return trim(f"{shown:.{len(str(scale)) - 1}f}") + "%"


def points(x):
    """0.2 -> +20, -0.031 -> -3.1"""
    text = pct(abs(x))[:-1]
    return text if text == "0" else ("-" if x < 0 else "+") + text


def about(share):
    if share >= 0.995:
        return "over 99%"
    return "under 1%" if share < 0.005 else f"about {round(100 * share)}%"


def num(x):
    """12.35, 0.0123, 1,250"""
    if abs(x) >= 1000:
        return f"{x:,.0f}"
    return trim(f"{x:.2f}") if abs(x) >= 1 or x == 0 else f"{x:.3g}"


def luck(p, alpha=None):
    """A p-value as text. 0.0496 is never rounded up to 0.05, which would look like a miss."""
    if p < 0.0005:
        return "under 0.001"
    if alpha is not None and p < alpha <= round(p, 3):
        return f"{math.floor(p * 1e4) / 1e4:.4f}"
    return f"{p:.3f}"


def how_often(p, alpha=None):
    """The same p-value as a share of the time: 0.596 -> 59.6%."""
    if p < 0.0005:
        return "under 0.1%"
    share = pct(p)
    if alpha is not None and p < alpha and float(share[:-1]) >= 100 * alpha:
        return f"{math.floor(p * 1e4) / 100:.2f}%"
    return share


def gap_line(p, alpha, if_same="they were equally good", gap="a gap this big"):
    """What p means. It is NOT the chance that the gap is luck."""
    return f"If {if_same}, {gap} would still show up {how_often(p, alpha)} of the time (p = {luck(p, alpha)})."


def probably(successes, tries, confidence):
    lo, hi = success_range(successes, tries, confidence)
    return f"probably {pct(lo)} to {pct(hi)}"


def plan_words(tries, failures):
    return f"{tries:,} tries with no failures" if failures == 0 else f"{tries:,} tries with at most {failures} failure(s)"


def pass_chance_line(tries, allowed, target):
    better = target + (1 - target) / 2
    return (f"A robot better than the target can still fail this plan: one that truly succeeds {pct(better)} of the time "
            f"passes it {about(chance_to_pass(tries, allowed, better))} of the time. Allowing more failures (--failures) gives a longer test that is easier to pass.")


def claim_verdict(successes, tries, target, confidence):
    """One sentence: can this robot claim at least `target`?"""
    seen = f"{tries - successes} failure(s) in {tries} tries"
    verdict = judge(successes, tries, target, confidence)
    if verdict == "YES":
        return f"YES. {seen} is enough to back up {pct(target)}."
    if verdict == "NO":
        return f"NO. {seen}: this robot is probably below {pct(target)}."
    low = "" if successes / tries >= target else f" looks below {pct(target)}, but that is too few tries to be sure"
    return (f"NOT YET. {seen}{low}. To back up {pct(target)}, run a new test: {plan_words(tries_needed(target, 0, confidence), 0)}. "
            "Adding tries to this one until it says YES is not safe: it makes a lucky YES too likely.")


def print_rate(label, successes, tries, confidence, wide=4, few=None, note=""):
    """   act   17 of 20   =    85%   probably 64% to 94.8%"""
    if few and tries < 20:
        note += f"  <- under 20 {few}, treat with care"
    print(f"   {label}{successes:>{wide}} of {tries:<{wide}} = {pct(successes / tries):>6}   {probably(successes, tries, confidence)}{note}")


def print_verdict(a, b, clear, level=False, what="tries"):
    if level:
        print(f"   Verdict: no gap at all. {a} and {b} scored the same.")
    elif clear:
        print(f"   Verdict: {a} is better than {b}.")
    else:
        print(f"   Verdict: not sure yet. {a} and {b} could be equally good. Run more {what}.")


def split_pairs(pairs):
    """(both worked, only the first, only the second, neither)"""
    seen = Counter(pairs)
    return seen[True, True], seen[True, False], seen[False, True], seen[False, False]


def print_matched(a, b, pairs, unmatched_p, alpha):
    both, only_a, only_b, neither = split_pairs(pairs)
    p = matched_luck(only_a, only_b)
    print(f"   Both succeeded: {both}    Both failed: {neither}")
    print(f"   Only {a} succeeded: {only_a}    Only {b} succeeded: {only_b}")
    print(f"   {gap_line(p, alpha)}  (matched episodes)")
    print(f"   Ignoring the matching, p would be {luck(unmatched_p, alpha)}.")
    return p


# ---------- reading files ----------

def tally(results):
    """(name, worked?) pairs -> {name: (successes, tries)}"""
    out = {}
    for name, ok in results:
        s, n = out.get(name, (0, 0))
        out[name] = s + ok, n + 1
    return out


def share(count):
    return count[0] / count[1]


def best_first(counts):
    return sorted(counts, key=lambda name: share(counts[name]), reverse=True)


def separator(first_line):
    """Comma, semicolon or tab. Excel saves with ; in many countries."""
    best = max(",;\t", key=first_line.count)
    return best if best in first_line else ","


def read_jsonl(f, path):
    """One JSON object per line, read like a CSV. Lists and objects are left out."""
    header, rows = {}, []
    for line_no, line in enumerate(f, start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"line {line_no} of {path} is not JSON ({e.msg})") from None
        if not isinstance(obj, dict):
            raise ValueError(f"line {line_no} of {path} is not a JSON object")
        row = {k: str(int(v) if isinstance(v, bool) else v) for k, v in obj.items() if isinstance(v, (int, float, str))}
        header.update(row)
        rows.append((line_no, row))
    return list(header), rows


def read_table(path):
    """Returns (column names, [(line number, row)], separator)."""
    with open(path, newline="", encoding="utf-8-sig") as f:  # -sig copes with Excel
        if path.lower().endswith((".jsonl", ".ndjson")):
            header, rows = read_jsonl(f, path)
            mark = None
        else:
            mark = separator(f.readline())
            f.seek(0)
            reader = csv.DictReader(f, delimiter=mark)
            rows = list(enumerate(reader, start=2))
            header = reader.fieldnames
    if not header:
        raise ValueError(f"{path} is empty")
    return header, rows, mark


def pick_column(header, options):
    lowered = {h.strip().lower(): h for h in header}
    return next((lowered[name] for name in options if name in lowered), None)


def cell(row, column):
    return (row.get(column) or "").strip() if column else ""


def read_rows(path, blanks=None):
    """
    Read tries from a CSV, a JSON-lines file or a lerobot-eval folder. Returns (rows, columns). Each row has
    brain, ok, reason, spot and cells (every column by lower-case name). Rows with no result yet are
    skipped, and noted in `blanks` as (line, brain).
    """
    if is_lerobot(path):
        episodes, _ = read_lerobot(path)
        several = len({ep[0] for ep in episodes}) > 1
        rows = [{"brain": run_name(path), "ok": ok, "reason": "", "spot": task if several else "", "cells": {}} for task, ok, _, _ in episodes]
        return rows, {"(tasks)"} if several else set()
    header, table, mark = read_table(path)
    brain_col, success_col, reason_col, spot_col = (pick_column(header, cols) for cols in (BRAIN_COLS, SUCCESS_COLS, REASON_COLS, SPOT_COLS))
    if success_col is None:
        raise ValueError(f"{path} needs a {'column' if mark else 'key'} called one of: {', '.join(SUCCESS_COLS)}")
    columns = {h.strip().lower() for h in header if h} | ({"reason"} if reason_col else set())
    rows = []
    for line_no, row in table:
        cells = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if isinstance(v, str)}
        brain, raw = cell(row, brain_col) or "all", cell(row, success_col).lower()
        if raw == "":
            if blanks is not None and any(cells.values()):
                blanks.append((line_no, brain))
            continue
        if raw not in YES | NO:
            raise ValueError(f"line {line_no}: '{row.get(success_col)}' is not a success value (use 1 or 0)")
        rows.append({"brain": brain, "ok": raw in YES, "reason": cell(row, reason_col), "spot": cell(row, spot_col), "cells": cells, "line": line_no})
    if not rows:
        raise ValueError(f"{path} has no tries in it")
    return rows, columns


def read_runs(path):
    """[(brain, worked?, reason)]"""
    return [(r["brain"], r["ok"], r["reason"]) for r in read_rows(path)[0]]


def one_brain(rows, path, brain, why):
    """The name of the one brain to look at, and its rows."""
    brains = sorted({r["brain"] for r in rows})
    if brain and brain not in brains:
        raise ValueError(f"no brain called '{brain}' in {path}. It has: {', '.join(brains)}")
    if not brain and len(brains) > 1:
        raise ValueError(f"{path} has {len(brains)} brains ({', '.join(brains)}). {why}: add --brain NAME")
    brain = brain or brains[0]
    return brain, [r for r in rows if r["brain"] == brain]


def read_scores(path):
    """{brain: [scores]}"""
    header, table, mark = read_table(path)
    brain_col, score_col = pick_column(header, BRAIN_COLS), pick_column(header, SCORE_COLS)
    if score_col is None:
        raise ValueError(f"{path} needs a column called one of: {', '.join(SCORE_COLS)}")
    groups = {}
    for line_no, row in table:
        raw = cell(row, score_col)
        if not raw:
            continue
        try:
            value = float(raw.replace(",", ".") if mark != "," and "." not in raw else raw)  # 0,85 means 0.85
        except ValueError:
            raise ValueError(f"line {line_no}: '{raw}' is not a number") from None
        if not math.isfinite(value):
            raise ValueError(f"line {line_no}: '{raw}' is not a usable number")
        groups.setdefault(cell(row, brain_col) or "all", []).append(value)
    if not groups:
        raise ValueError(f"{path} has no tries in it")
    return groups


def split_reasons(text):
    """"dropped; stuck" -> ["dropped", "stuck"], each once."""
    names = {}
    for part in text.replace("|", ";").split(";"):
        name = " ".join(part.split())
        if name:
            names.setdefault(name.lower(), name)
    return list(names.values())


def count_reasons(cells):
    """Tries per reason, and whether any try had more than one. "Dropped" and "dropped" are the same."""
    counts, spelling, several = {}, {}, False
    for text in cells:
        names = split_reasons(text) or ["(no reason given)"]
        several |= len(names) > 1
        for name in names:
            key = spelling.setdefault(name.lower(), name)
            counts[key] = counts.get(key, 0) + 1
    return counts, several


def in_run_order(rows):
    """Rows in the order they were run, by a run / order / try / trial column if every row has a number there."""
    for col in ORDER_COLS:
        try:
            keys = [float(r["cells"].get(col, "")) for r in rows]
        except ValueError:
            continue
        return [r for _, r in sorted(zip(keys, rows), key=lambda kr: kr[0])], f"the {col} column"
    return list(rows), "the order of the rows in the file"


def drift_check(outcomes, confidence=0.95):
    """Did the robot change during the test? First half against second half. None if there are too few tries."""
    n = len(outcomes)
    if n < DRIFT_MIN_TRIES:
        return None
    half = n // 2
    first, second = (sum(outcomes[:half]), half), (sum(outcomes[half:]), n - half)
    p = fisher_two_sided(*first, *second)
    return {"first": first, "second": second, "luck": p, "moved": p < 1 - confidence}


def drift_line(drift):
    (a, an), (b, bn) = drift["first"], drift["second"]
    halves = f"first half {a} of {an}, second half {b} of {bn}"
    if not drift["moved"]:
        return f"No sign the robot changed during the test ({halves})."
    return (f"The success rate {'dropped' if b / bn < a / an else 'rose'} during the test: {halves}. If nothing had changed, a gap this big would show up "
            f"{how_often(drift['luck'])} of the time (p = {luck(drift['luck'])}). Find out what changed before trusting the verdict.")


# ---------- small questions: range, need, compare, compare-plan ----------

def cmd_range(args):
    s, n, conf = args.successes, args.tries, args.confidence
    lo, hi = success_range(s, n, conf)
    print(f"{s} of {n} = {pct(s / n)} measured")
    print(f"The real success rate is probably between {pct(lo)} and {pct(hi)} ({pct(conf)} confidence)")
    if hi - lo > 0.3:
        print("That range is wide. More tries would narrow it.")
    if s == n:
        print(f"No failures seen. That only proves the failure rate is probably below {pct(1 - lo)}.")


def cmd_need(args):
    n = tries_needed(args.target, args.failures, args.confidence)
    print(f"To claim at least {pct(args.target)} success ({pct(args.confidence)} confidence),")
    print(f"you need {n} tries {'with no failures' if args.failures == 0 else f'with at most {args.failures} failure(s)'}.")
    if args.failures == 0:
        print(f"Rule of thumb check: 3 / (1 - {args.target}) = {3 / (1 - args.target):.0f}")


def cmd_compare(args):
    a, b, conf = (args.a_succ, args.a_tries), (args.b_succ, args.b_tries), args.confidence
    check_counts(*a, "A: ")
    check_counts(*b, "B: ")
    p = fisher_two_sided(*a, *b)
    for name, (s, n) in (("A", a), ("B", b)):
        print(f"{name}: {s} of {n} = {pct(s / n)}  ({probably(s, n, conf)})")
    gap, low, high = gap_range(*a, *b, conf)
    print(f"Gap: A minus B = {points(gap)} points  (probably {points(low)} to {points(high)})")
    print(gap_line(p, 1 - conf, "A and B were equally good"))
    if p < 1 - conf:
        print(f"Verdict: {'A' if gap > 0 else 'B'} is better. Equally good brains would show a gap this big less than {pct(1 - conf)} of the time.")
    else:
        print("Verdict: not sure yet. The gap could be luck. Run more tries before claiming a difference.")


def cmd_compare_plan(args):
    conf = args.confidence
    n, exact, _ = tries_to_compare(args.a_rate, args.b_rate, conf, args.chance)
    better, worse = max(args.a_rate, args.b_rate), min(args.a_rate, args.b_rate)
    print(f"To tell {pct(better)} from {pct(worse)} ({pct(conf)} confidence),")
    print(f"you need about {n:,} tries each ({2 * n:,} in all) to find the gap {about(args.chance)} of the time.")
    if exact:
        print("\nTries each   Chance the test finds the gap")
        for size in [size for size in (10, 20, 40, 80, 160) if size < n] + [n]:
            print(f"   {size:>7,}   {about(chance_to_tell(size, better, worse, conf))}")
    else:
        print("(Over 400 tries each, this is the textbook estimate, not an exact count.)")
    print("\nThese are the tries you need if your guesses at the two rates are right. A smaller real gap needs more.")
    print("If both brains can run the very same episodes (same seeds), matching them can settle it with fewer.")


# ---------- report and scores ----------

def cmd_report(args):
    check_target(args.target)
    conf, target, blanks = args.confidence, args.target, []
    rows, _ = read_rows(args.file, blanks)
    brains = tally((r["brain"], r["ok"]) for r in rows)
    ranked = best_first(brains)
    width = max(map(len, brains))
    section = itertools.count(1)

    print(f"REPORT: {args.file}  ({len(rows)} tries, {pct(conf)} confidence)")
    print(f"\n{next(section)}. Success rate per brain")
    for brain in ranked:
        print_rate(f"{brain:<{width}}  ", *brains[brain], conf, few="tries")

    if len(ranked) > 1:
        a, b = ranked[:2]
        p = fisher_two_sided(*brains[a], *brains[b])
        print(f"\n{next(section)}. Is the top brain really the best?  {a} vs {b}")
        print(f"   {gap_line(p, 1 - conf)}")
        print_verdict(a, b, p < 1 - conf)

    failures = [r["reason"] for r in rows if not r["ok"]]
    print(f"\n{next(section)}. Why it failed  ({len(failures)} failed tries)")
    if not failures:
        print("   No failures in this file.")
    counts, several = count_reasons(failures)
    for reason, k in sorted(counts.items(), key=lambda kv: kv[1], reverse=True):
        print(f"   {reason:<20} {k:>4}  = {pct(k / len(failures)):>6} of failures   {probably(k, len(failures), conf)}")
    if several:
        print("   (Some tries list more than one reason, so these add up to more than 100%.)")

    spots = tally((r["spot"], r["ok"]) for r in rows if r["spot"])
    if len(spots) > 1:
        print(f"\n{next(section)}. Success by spot (does it only fail in certain places?)")
        wide = max(map(len, spots))
        for spot in sorted(spots, key=lambda k: (k[:1], int(k[1:]) if k[1:].isdigit() else 0, k)):  # T2 before T10
            print_rate(f"{spot:<{wide}}  ", *spots[spot], conf, wide=3)
        if min(n for _, n in spots.values()) < 10:
            print("   (Few tries per spot, so these ranges are wide: use them to find problem spots, not to prove anything.)")

    drifts = []
    for brain in ranked:
        mine, how = in_run_order([r for r in rows if r["brain"] == brain])
        found = "line" in mine[0] and drift_check([r["ok"] for r in mine], conf)  # lerobot-eval doesn't save the order
        if found:
            drifts.append((brain, found, how))
    if drifts:
        print(f"\n{next(section)}. Did the robot change during the test?")
        for brain, found, how in drifts:
            print(f"   {brain:<{width}}  {'HEADS UP. ' if found['moved'] else ''}{drift_line(found)}")
        print(f"   (Tries taken in {how}. Only a big change shows up: a slow slide in a short test will not.)")

    if target:
        print(f"\n{next(section)}. Can you claim at least {pct(target)} success? ({pct(conf)} confidence)")
        for brain in ranked:
            print(f"   {brain:<{width}}  {claim_verdict(*brains[brain], target, conf)}")

    s, n = sum(r["ok"] for r in rows), len(rows)
    print(f"\nOverall: {s} of {n} = {pct(s / n)}, {probably(s, n, conf)}")
    if blanks:
        print(f"Note: {len(blanks)} planned tries are not filled in yet (left out above).")
        if target:
            print(f"      A plan only gives its verdict once every planned try is run. To stop early safely, use: {run_as()} test")


def cmd_scores(args):
    groups, conf, rng = read_scores(args.file), args.confidence, random.Random(args.seed)
    ranked = sorted(groups.items(), key=lambda kv: mean(kv[1]) * (-1 if args.lower_is_better else 1), reverse=True)
    width = max(map(len, groups))
    print(f"SCORES: {args.file}  ({sum(map(len, groups.values()))} tries, {pct(conf)} confidence, {'lower' if args.lower_is_better else 'higher'} is better)")
    print("\n1. Average score per brain")
    for brain, xs in ranked:
        if len(xs) < 2:
            print(f"   {brain:<{width}}  {len(xs):>4} try    average {num(mean(xs)):>8}   (need 2+ tries for a range)")
            continue
        lo, hi = average_range(xs, conf, rng)
        flag = "  <- under 10 tries, range is likely too narrow" if len(xs) < 10 else ""
        print(f"   {brain:<{width}}  {len(xs):>4} tries  average {num(mean(xs)):>8}   probably {num(lo)} to {num(hi)}{flag}")

    if len(ranked) < 2 or min(len(ranked[0][1]), len(ranked[1][1])) < 2:
        return
    (a, xa), (b, xb) = ranked[:2]
    lo, hi = difference_range(xa, xb, conf, rng)
    p = permutation_p(xa, xb, rng)
    print(f"\n2. Is the top brain really the best?  {a} vs {b}")
    print(f"   Gap in averages: {num(mean(xa) - mean(xb))}  (probably {num(lo)} to {num(hi)})")
    print(f"   {gap_line(p, 1 - conf, gap='a gap in averages this big')}")
    print_verdict(a, b, p < 1 - conf)
    floor = smallest_p(len(xa), len(xb))
    if floor >= 1 - conf:
        have = f"{len(xa)} tries each" if len(xa) == len(xb) else f"{len(xa)} and {len(xb)} tries"
        print(f"   With only {have}, even a gap with no overlap shows up {pct(floor)} of the time by chance,")
        print(f"   so this test can't settle it. Run at least {tries_each_to_settle(conf)} tries of each.")


# ---------- plan and test: a checklist, and the helper that walks through it ----------

def parse_list(text):
    return [x.strip() for x in text.split(",") if x.strip()]


def make_plan(target, failures, confidence, spots, brains, seed):
    """Returns (rows, tries per brain, tries per spot, failures allowed)."""
    per_spot = math.ceil(tries_needed(target, failures, confidence) / len(spots))
    total = per_spot * len(spots)
    while can_claim(failures + 1, total, target, confidence):
        failures += 1  # filling every spot evenly can buy an extra failure
    trials = [(brain, spot) for brain in brains for spot in spots for _ in range(per_spot)]
    random.Random(seed).shuffle(trials)
    rows = [{"run": i, "brain": b, "spot": sp, "success": "", "reason": "", "notes": ""} for i, (b, sp) in enumerate(trials, 1)]
    return rows, total, per_spot, failures


def plan_from(args):
    """make_plan with what was typed. Also returns the spots and brains."""
    check_target(args.target)
    spots = SPOT_GROUPS.get(args.spots.lower()) or parse_list(args.spots)
    if not spots:
        raise ValueError("--spots needs a group (training, between, outside, all) or a list like T1,T2,T3")
    if len(set(spots)) != len(spots):
        raise ValueError("--spots lists the same spot twice")
    brains = parse_list(args.brains) or ["robot"]
    return make_plan(args.target, args.failures, args.confidence, spots, brains, args.seed), spots, brains


def save_plan(path, rows):
    """Write a spare file, then swap it in, so a power cut never leaves half a file."""
    with open(path + ".saving", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=PLAN_FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(path + ".saving", path)


def read_plan(path):
    header, table, _ = read_table(path)
    missing = [c for c in PLAN_FIELDS if c not in header]
    if missing:
        raise ValueError(f"{path} is not a test checklist (no column called {missing[0]}). Make one with: {run_as()} plan")
    if not table:
        raise ValueError(f"{path} has no tries in it")
    rows = [{c: cell(row, c) for c in PLAN_FIELDS} for _, row in table]
    for (line, _), row in zip(table, rows):
        if row["success"] not in ("", "0", "1"):
            raise ValueError(f"{path} line {line}: success must be 1, 0 or empty, not '{row['success']}'")
    return rows


def cmd_plan(args):
    (rows, total, per_spot, allowed), spots, brains = plan_from(args)
    save_plan(args.out, rows)
    print(f"PLAN: prove at least {pct(args.target)} success ({pct(args.confidence)} confidence)")
    print(f"\nTries per brain: {total}  ({per_spot} at each of {len(spots)} spots: {', '.join(spots)})")
    if len(brains) > 1:
        print(f"Brains: {', '.join(brains)}  ({total * len(brains)} tries in all, mixed together)")
    print(f"Pass rule: at most {allowed} failure(s) in {total} tries means you can claim at least {pct(args.target)}.")
    print(pass_chance_line(total, allowed, args.target))
    print(f"Order is shuffled so easy and hard spots don't bunch up (seed {args.seed}, same seed gives the same order).")
    print(f"\nWrote {args.out}. For each run, put the robot's object on that spot, run it, then fill in:")
    print("   success: 1 if it worked, 0 if not")
    print("   reason:  if it failed, the first thing that went wrong (missed_grasp, dropped, ...)")
    print(f"\nThen: {run_as()} report {args.out} --target {args.target}")


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        return None


def ask_reason():
    print("   What went wrong? More than one thing: put ; between them, first one first (like 1;3).")
    print("   " + "   ".join(f"{i} {name}" for i, name in enumerate(REASONS, 1)))
    answer = ask("   Number, or type your own (Enter to skip): ") or ""
    names = {str(i): name for i, name in enumerate(REASONS, 1)}
    parts = split_reasons(answer.replace(",", " "))  # a comma would break the CSV
    return "; ".join(split_reasons("; ".join(names.get(part.lstrip("0"), part) for part in parts)))


def plan_scores(rows):
    """{brain: (successes, tries done, tries planned)}"""
    done = tally((r["brain"], r["success"] == "1") for r in rows if r["success"])
    planned = Counter(r["brain"] for r in rows)
    return {brain: (*done.get(brain, (0, 0)), planned[brain]) for brain in sorted(planned)}


def cmd_test(args):
    conf, target, path = args.confidence, args.target, args.file
    check_target(target)
    if os.path.exists(path):
        rows = read_plan(path)
        print(f"Picking up {path}: {sum(r['success'] != '' for r in rows)} of {len(rows)} tries already done.")
    else:
        (rows, total, _, allowed), _, brains = plan_from(args)
        save_plan(path, rows)
        print(f"New test: {len(rows)} tries to prove at least {pct(target)} success ({pct(conf)} confidence).")
        print(f"Pass rule: at most {allowed} failure(s) in {total} tries{' per brain' if len(brains) > 1 else ''}.")
        print(pass_chance_line(total, allowed, target))
        print(f"Saved as {path}. You can quit any time and carry on later with the same command.")
    print("For each try: y = it worked, n = it failed, u = undo the last one, q = quit.\n")

    several = len(plan_scores(rows)) > 1
    states = {"YES": f"settled: YES, it clears {pct(target)}", "NO": f"settled: NO, it is below {pct(target)}", None: "not settled yet"}

    def settled(brain):
        s, n, _ = plan_scores(rows)[brain]
        return early_verdict(s, n, target, early_stop_confidence(conf))

    def print_scores(finished=False):
        for brain, (s, n, _) in plan_scores(rows).items():
            if n:
                label = f"{brain}: " if several else ""
                print(f"   {label}{s} of {n}" + (f" = {pct(s / n)}" if finished else f" so far = {pct(s / n)}   ({states[settled(brain)]})"))

    def lost():
        """Brains that can't end in YES any more, even if every try left works."""
        return {b for b, (s, n, planned) in plan_scores(rows).items() if not can_claim(n - s, planned, target, conf)}

    warned, stopped_early = lost(), False
    while True:
        todo = [r for r in rows if r["success"] == ""]
        if not todo:
            break
        if not args.keep_going and all(settled(b) for b in plan_scores(rows)):
            stopped_early = True
            break
        row = todo[0]
        who = f" with {row['brain']}" if several else ""
        answer = ask(f"Try {len(rows) - len(todo) + 1} of {len(rows)}: put the object on {row['spot']}{who}. Did it work? [y/n/u/q] ")
        answer = "q" if answer is None else answer.lower()
        if answer in ("q", "quit"):
            break
        if answer in ("u", "undo"):
            filled = [r for r in rows if r["success"]]
            if not filled:
                print("   Nothing to undo yet.")
                continue
            filled[-1].update(success="", reason="")
            save_plan(path, rows)
            print(f"   Undone: the try on {filled[-1]['spot']} is open again.")
            continue
        if answer not in YES | NO:
            print("   Type y if it worked or n if it failed.")
            continue
        row["success"] = "1" if answer in YES else "0"
        row["reason"] = "" if answer in YES else ask_reason()
        save_plan(path, rows)
        print_scores()
        for brain in lost() - warned:
            warned.add(brain)
            s, n, planned = plan_scores(rows)[brain]
            print(f"   Heads up: this plan can no longer end in YES{f' for {brain}' if several else ''}. {n - s} failure(s) in {planned} tries is too many to back up {pct(target)},")
            print("   even if every try left works. Keep going to see where it fails, or stop (q) and fix the robot first.")

    left = sum(r["success"] == "" for r in rows)
    if left == len(rows):
        print(f"\nNothing recorded yet. Run the same command again when you are ready: it is saved in {path}.")
        return
    if stopped_early:
        print("\nYou can stop here. The answer is settled, and this rule is safe to check after every try:")
    elif left:
        print(f"\nStopped with {left} tries to go. Everything so far is saved in {path}:")
    else:
        print("\nAll tries done:")
    print_scores(finished=not left)
    if stopped_early:
        print(f"   ({left} planned tries were not needed. Add --keep-going if you want to run them anyway.)")
    if not left:
        print(f"\nCan you claim at least {pct(target)} success? ({pct(conf)} confidence)")
        for brain, (s, n, _) in plan_scores(rows).items():
            print(f"   {f'{brain}: ' if several else ''}{claim_verdict(s, n, target, conf)}")
    brain_flag = f" --brain {next(iter(plan_scores(rows)))}" if several else ""
    print(f"\nFor the full verdict and the one-page report: {run_as()} ship {path} --target {target:g}{brain_flag}")


# ---------- lerobot-eval results ----------

def is_lerobot(path):
    return os.path.isdir(path) or path.lower().endswith(".json")


def find_eval_info(path):
    """The eval_info.json at this path, or the only one inside this folder."""
    if os.path.isfile(path):
        return path
    if not os.path.isdir(path):
        raise ValueError(f"{path} does not exist")
    direct = os.path.join(path, "eval_info.json")
    if os.path.isfile(direct):
        return direct
    found = sorted(os.path.join(root, "eval_info.json") for root, _, files in os.walk(path) if "eval_info.json" in files)
    if not found:
        raise ValueError(f"no eval_info.json in {path}. Point at the folder lerobot-eval wrote (its --output_dir).")
    if len(found) > 1:
        shown = "\n  ".join(os.path.dirname(f) for f in found[:10])
        raise ValueError(f"{path} holds {len(found)} eval runs. Name the one(s) you want:\n  {shown}")
    return found[0]


def run_name(path):
    return os.path.basename(os.path.abspath(os.path.dirname(find_eval_info(path)) or "."))


def read_lerobot(path):
    """
    Returns ([(task, worked?, reward, seed)], {task: its instruction}). Reads all three layouts lerobot-eval
    has used: per_task with per_episode (newest), per_task with lists, and per_episode at the top (oldest).
    """
    file = find_eval_info(path)
    with open(file, encoding="utf-8") as f:
        try:
            info = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f"{file} is not valid JSON ({e})") from None
    if not isinstance(info, dict):
        raise ValueError(f"{file} does not look like a lerobot-eval result")

    if isinstance(info.get("per_task"), list):
        tasks = [(f"{t.get('task_group', 'task')}_{t.get('task_id', 0)}", t.get("metrics") or {}) for t in info["per_task"]]
    elif isinstance(info.get("per_episode"), list):
        tasks = [("all", info)]
    else:
        raise ValueError(f"{file} does not look like a lerobot-eval result (no per_task or per_episode in it)")
    episodes = []
    for task, metrics in tasks:
        found = metrics.get("per_episode")
        if not found:
            worked, rewards = metrics.get("successes") or [], metrics.get("sum_rewards") or []
            found = [{"success": ok, "sum_reward": r} for ok, r in itertools.zip_longest(worked, rewards[:len(worked)])]
        for ep in found:
            reward = ep.get("sum_reward")
            usable = isinstance(reward, (int, float)) and math.isfinite(reward)
            episodes.append((task, bool(ep["success"]), float(reward) if usable else None, ep.get("seed")))
    if not episodes:
        raise ValueError(f"{file} has no episodes in it")

    task_text = {}
    try:
        with open(os.path.join(os.path.dirname(file), "task_descriptions.json"), encoding="utf-8") as f:
            task_text = {k: str(v) for k, v in json.load(f).items()}
    except (OSError, ValueError, AttributeError):
        pass  # nice to have, never a reason to fail
    return episodes, task_text


def by_start(starts, outcomes):
    """{start: worked?}, or None if any start is missing or used twice, because then tries can't be matched."""
    return dict(zip(starts, outcomes)) if None not in starts and len(set(starts)) == len(starts) else None


def has_seed(seed):
    return isinstance(seed, (int, str)) and not isinstance(seed, bool)


def match_by_seed(a, b):
    """(matched pairs or None, how many episodes line up). Matched only if both ran exactly the same tasks and seeds."""
    a, b = (by_start([(task, seed) if has_seed(seed) else None for task, _, _, seed in run], [ok for _, ok, _, _ in run]) for run in (a, b))
    if a is None or b is None:
        return None, 0
    shared = sorted(a.keys() & b.keys(), key=str)
    return [(a[k], b[k]) for k in shared] if len(shared) == len(a) == len(b) else None, len(shared)


def task_order(task):
    head, _, tail = task.rpartition("_")
    return (head, int(tail)) if tail.isdigit() else (task, 0)


def cmd_lerobot(args):
    conf, target = args.confidence, args.target
    if len(set(args.runs)) != len(args.runs):
        raise ValueError("the same run is listed twice")
    names = [run_name(p) for p in args.runs]
    if len(set(names)) != len(names):
        names = args.runs
    runs, task_text = {}, {}
    for name, path in zip(names, args.runs):
        runs[name], text = read_lerobot(path)
        task_text.update(text)
    totals = {name: (sum(ep[1] for ep in episodes), len(episodes)) for name, episodes in runs.items()}
    tasks = {name: tally(ep[:2] for ep in episodes) for name, episodes in runs.items()}
    ranked = best_first(totals)
    several, width, section = len(runs) > 1, max(map(len, names)), itertools.count(1)

    def label(name):
        return f"{name:<{width}}  " if several else ""

    def describe(task):
        text = task_text.get(task, "")
        return f"   {text[:57].rstrip() + '...' if len(text) > 60 else text}" if text else ""

    total = sum(n for _, n in totals.values())
    print(f"LEROBOT EVAL: {' vs '.join(ranked) if several else args.runs[0]}  ({f'{len(runs)} runs, ' if several else ''}{total} episodes, {pct(conf)} confidence)")
    print(f"\n{next(section)}. Overall success{' per run' if several else ''}")
    for name in ranked:
        if several:
            print_rate(label(name), *totals[name], conf, few="episodes")
        else:
            s, n = totals[name]
            print(f"   {s} of {n} = {pct(s / n)}   {probably(s, n, conf)}{'  <- under 20 episodes, treat with care' if n < 20 else ''}")

    if several:
        a, b = ranked[:2]
        p = fisher_two_sided(*totals[a], *totals[b])
        pairs, lined_up = match_by_seed(runs[a], runs[b])
        print(f"\n{next(section)}. Is the top run really the best?  {a} vs {b}")
        if pairs:
            print(f"   Both runs used the same {len(pairs)} seeds, so each episode is compared with its twin.")
            p = print_matched(a, b, pairs, p, 1 - conf)
        else:
            print(f"   {gap_line(p, 1 - conf)}")
            if lined_up:
                print(f"   (Only {lined_up} episodes share a task and seed, so they can't be matched one to one.)")
            else:
                print("   (The runs don't share seeds, so episodes can't be matched one to one.")
                print("    Tip: run lerobot-eval with the same --seed for both and the test gets sharper.)")
        print_verdict(a, b, p < 1 - conf, share(totals[a]) == share(totals[b]), "episodes")

        ta, tb = tasks[a], tasks[b]
        shared = [t for t in ta if t in tb]
        if len(shared) > 1:
            gaps = {t: share(ta[t]) - share(tb[t]) for t in shared}
            rows = sorted(shared, key=lambda t: (-abs(gaps[t]), task_order(t)))
            shown = rows if args.all_tasks else rows[:15]
            tw, cw = max(map(len, shown + ["task"])), max(len(a), len(b), 9)
            print(f"\n{next(section)}. Where they differ  ({len(shared)} tasks, biggest gaps first)")
            print(f"   {'task':<{tw}}  {a:<{cw}}  {b:<{cw}}  gap")
            for t in shown:
                ca, cb = (f"{s} of {n}" for s, n in (ta[t], tb[t]))
                print(f"   {t:<{tw}}  {ca:<{cw}}  {cb:<{cw}}  {round(100 * gaps[t]):+d} points{describe(t)}")
            if len(shown) < len(rows):
                print(f"   ... and {len(rows) - len(shown)} more tasks with smaller gaps. Add --all-tasks to see them.")
            print("   (Per-task counts are small, so a single gap here can easily be luck: use them to see where to look.)")
            if len(shared) < max(len(ta), len(tb)):
                print(f"   (The runs don't cover the same tasks: only the {len(shared)} they share are listed.)")

    elif len(tasks[ranked[0]]) > 1:
        counts = tasks[ranked[0]]
        rows = sorted(counts, key=lambda t: (share(counts[t]), task_order(t)))
        shown = rows if args.all_tasks else rows[:15]
        tw = max(map(len, shown))
        print(f"\n{next(section)}. Success per task  ({len(counts)} tasks, lowest first)")
        for t in shown:
            print_rate(f"{t:<{tw}}  ", *counts[t], conf, wide=3, note=describe(t))
        if len(shown) < len(rows):
            print(f"   ... and {len(rows) - len(shown)} more tasks doing better. Add --all-tasks to see them.")
        if min(n for _, n in counts.values()) < 20:
            print("   (Few episodes per task, so these ranges are wide: use them to find weak tasks, not to prove anything.)")
        differ = tasks_clearly_differ(list(counts.values()), conf)
        if differ:
            print(f"   These tasks clearly differ: the weakest succeeds at most {pct(differ[0])} of the time, the strongest at least {pct(differ[1])}.")
            print("   So the range in section 1 only describes this mix of tasks. For a task you haven't tested,")
            print(f"   you have {len(counts)} tasks of evidence, not {total} separate tries.")

    if target is not None:
        check_target(target)
        print(f"\n{next(section)}. Can you claim at least {pct(target)} success? ({pct(conf)} confidence)")
        for name in ranked:
            print(f"   {label(name)}{claim_verdict(*totals[name], target, conf)}")
    if not several:
        print(f"\nTo check one checkpoint against another: {run_as()} lerobot run_a run_b")


# ---------- LeBox results ----------

LEBOX_KEY = ("suite", "version", "level", "group", "code", "episode", "seed")
LEBOX_PATH_FILLER = {"pretrained_model", "last", "checkpoints", "checkpoint", "model", "."}


def read_lebox(path):
    """Episodes from a LeBox results.jsonl (or its folder), in the order they were run."""
    source = os.path.join(path, "results.jsonl") if os.path.isdir(path) else path
    episodes = []
    with open(source, encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                result = rec["result"]
                ok = result["success"]
            except (ValueError, KeyError, TypeError):
                raise ValueError(f"{source}, line {line_no}: not a LeBox result (needs a \"result\" with \"success\")") from None
            if not isinstance(ok, bool):
                raise ValueError(f"{source}, line {line_no}: \"success\" must be true or false")
            outcome = str(result.get("outcome") or ("success" if ok else "failed"))
            key = tuple(rec.get(k) for k in LEBOX_KEY)
            code = rec.get("code") or rec.get("task") or result.get("task") or "task"
            episodes.append({
                "policy": rec.get("policy"),
                "task": f"{rec['level']} {code}" if rec.get("level") else str(code),
                "key": key if any(k is not None for k in key[2:]) else None,
                "ok": ok,
                "outcome": outcome,
                "aborted": outcome == "aborted",
                "reason": result.get("abort_reason"),
                "steps_total": int(result.get("steps_total") or 1),
                "steps_done": int(result.get("steps_completed") or ok),
            })
    if not episodes:
        raise ValueError(f"{source} has no episodes in it")
    return episodes


def lebox_labels(names):
    """Short names for policies: the last bits of the checkpoint path that tell them apart."""
    parts = {n: [p for p in str(n).replace("\\", "/").split("/") if p and p not in LEBOX_PATH_FILLER] or [str(n)] for n in names}
    for depth in range(1, 1 + max(map(len, parts.values()))):
        labels = {n: "/".join(p[-depth:]) for n, p in parts.items()}
        if len(set(labels.values())) == len(labels):
            return labels
    return {n: str(n) for n in names}


def lebox_groups(paths):
    """{policy: episodes}. A file that doesn't name its policy goes by its folder."""
    folders = [os.path.basename(os.path.abspath(p if os.path.isdir(p) else os.path.dirname(p) or ".")) for p in paths]
    if len(set(folders)) < len(folders):
        folders = paths
    groups = {}
    for path, folder in zip(paths, folders):
        for e in read_lebox(path):
            groups.setdefault(folder if e["policy"] is None else e["policy"], []).append(e)
    labels = lebox_labels(list(groups))
    return {labels[k]: v for k, v in groups.items()}


def lebox_pairs(a, b):
    """(a worked?, b worked?) for every episode both ran from the same planned start."""
    a, b = (by_start([e["key"] for e in eps], [e["ok"] for e in eps]) for eps in (a, b))
    return [(a[k], b[k]) for k in sorted(a.keys() & b.keys(), key=str)] if a and b else []


def step_chain(eps):
    """[(step, finished it, reached it)] over the tasks with more than one step."""
    multi = [e for e in eps if e["steps_total"] > 1]
    chain = []
    for i in range(1, max((e["steps_total"] for e in multi), default=0) + 1):
        reached = [e for e in multi if e["steps_total"] >= i and e["steps_done"] >= i - 1]
        if reached:
            chain.append((i, sum(e["steps_done"] >= i for e in reached), len(reached)))
    return chain


def by_task(eps):
    out = {}
    for e in eps:
        out.setdefault(e["task"], []).append(e["ok"])
    return out


def task_drift(eps):
    """
    Early against late, each task only with itself: LeBox runs its tasks in a fixed order, so a plain
    half-and-half split would mistake "hard tasks come last" for a change.
    Returns None or (early wins, late wins, pairs, only early, only late, p).
    """
    pairs = []
    for outs in by_task(eps).values():
        half = len(outs) // 2
        pairs += zip(outs[:half], outs[len(outs) - half:])
    if 2 * len(pairs) < DRIFT_MIN_TRIES:
        return None
    both, only_early, only_late, _ = split_pairs(pairs)
    return both + only_early, both + only_late, len(pairs), only_early, only_late, matched_luck(only_early, only_late)


def clean_tries_to_settle(s, f, target, confidence, most=2000):
    """How many more successes in a row would settle it as YES, or None."""
    for extra in range(max(0, MIN_TRIES_TO_SETTLE - s - f), most + 1):
        if settled_any_time(s + extra, f, target, confidence) == "YES":
            return extra
    return None


def cmd_lebox(args):
    conf, target = args.confidence, args.target
    if len(set(args.results)) != len(args.results):
        raise ValueError("the same results file is listed twice")
    groups = lebox_groups(args.results)
    aborted = [e for eps in groups.values() for e in eps if e["aborted"]]
    if not args.count_aborted:
        groups = {name: [e for e in eps if not e["aborted"]] for name, eps in groups.items()}
        for name, eps in groups.items():
            if not eps:
                raise ValueError(f"every episode of {name} was aborted, so there is nothing to score")
    totals = {name: (sum(e["ok"] for e in eps), len(eps)) for name, eps in groups.items()}
    ranked = best_first(totals)
    several, width, section = len(ranked) > 1, max(map(len, ranked)), itertools.count(1)
    indent = "      " if several else "   "

    def name_line(name):
        if several:
            print(f"   {name}:")

    tasks = {e["task"] for eps in groups.values() for e in eps}
    print(f"LEBOX RESULTS: {' vs '.join(ranked)}  ({sum(n for _, n in totals.values())} episodes, "
          f"{len(tasks)} task{'s' if len(tasks) != 1 else ''}, {pct(conf)} confidence)")
    if aborted and args.count_aborted:
        print(f"   {len(aborted)} aborted episode(s) are counted as failures (--count-aborted).")
    elif aborted:
        why = "; ".join(sorted({str(e["reason"]) for e in aborted if e["reason"]})[:3])
        print(f"   {len(aborted)} aborted episode(s) are left out: they were stopped from outside, not scored.{f' ({why})' if why else ''}")
        print("   LeBox's own report counts them, so its totals can differ. Add --count-aborted to count them as failures.")

    print(f"\n{next(section)}. Success{' per policy' if several else ''}")
    for name in ranked:
        print_rate(f"{name:<{width}}  " if several else "", *totals[name], conf, few="episodes")

    if several:
        a, b = ranked[:2]
        pairs = lebox_pairs(groups[a], groups[b])
        p = fisher_two_sided(*totals[a], *totals[b])
        print(f"\n{next(section)}. Is {a} really better than {b}?")
        if len(pairs) >= 10:
            print(f"   {len(pairs)} episodes started from the same planned position for both, so each is compared with its twin.")
            p = print_matched(a, b, pairs, p, 1 - conf)
            if len(pairs) < min(totals[a][1], totals[b][1]):
                print(f"   (Only the {len(pairs)} episodes both ran are matched; the rest are left out of this test.)")
        else:
            print(f"   {gap_line(p, 1 - conf)}")
            print(f"   (Only {len(pairs)} episodes share a planned start, too few to match." if pairs else
                  "   (The two runs don't share planned starts, so episodes can't be matched one to one.")
            print("    Run both policies through the same suite and seed and the test gets sharper.)")
        print_verdict(a, b, p < 1 - conf, share(totals[a]) == share(totals[b]), "episodes")
        if len(ranked) > 2:
            print(f"   ({len(ranked) - 2} more policies are in the file; only the top two are compared here.)")

    print(f"\n{next(section)}. Why episodes failed  (LeBox's own outcome, read from the encoders, not judged by a person)")
    late = False
    for name in ranked:
        name_line(name)
        fails = Counter(e["outcome"] for e in groups[name] if not e["ok"])
        late |= "late" in fails
        if not fails:
            print(f"{indent}no failures")
            continue
        wide, n = max(map(len, fails)), sum(fails.values())
        for outcome, k in sorted(fails.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"{indent}{outcome:<{wide}}  {k:>3} of {n} failures = {pct(k / n):>6}   {probably(k, n, conf)}")
    if late:
        print("   ('late' means the goal was reached after the time limit. LeBox scores it as a failure, and so does this.)")

    chains = {name: step_chain(groups[name]) for name in ranked}
    if any(len(chain) > 1 for chain in chains.values()):
        print(f"\n{next(section)}. How far episodes got  (tasks with more than one step)")
        for name, chain in chains.items():
            if len(chain) < 2:
                continue
            name_line(name)
            worst = min(chain, key=lambda c: (c[1] / c[2], -c[2]))
            for step in chain:
                i, got, tried = step
                before = "started" if i == 1 else f"finished step {i - 1}"
                mark = "  <- weakest step" if step == worst and got < tried else ""
                print(f"{indent}step {i}: {got:>3} of {tried:<3} that {before} = {pct(got / tried):>6}   {probably(got, tried, conf)}{mark}")
        print("   (Each step counts only the episodes that got that far, so a weak late step isn't hidden by early failures.)")

    print(f"\n{next(section)}. Did the robot change during the session?  (early vs late, each task compared with itself)")
    for name in ranked:
        drift = task_drift(groups[name])
        label = f"{name}: " if several else ""
        if drift is None:
            print(f"   {label}too few repeats of the same tasks to check (need {DRIFT_MIN_TRIES // 2} pairs).")
            continue
        early, late, n, _, _, p = drift
        halves = f"early {early} of {n}, late {late} of {n}"
        if p < 1 - conf:
            print(f"   {label}HEADS UP. Success {'dropped' if late < early else 'rose'} later in the session ({halves}). "
                  f"If nothing had changed, a split this lopsided would show up {how_often(p)} of the time (p = {luck(p)}).")
            print(f"   {' ' * len(label)}Check the servos (heat), the gripper and the box before trusting the numbers above.")
        else:
            print(f"   {label}No sign of a change ({halves}; p = {luck(p)}). It only catches a clear change.")

    if target is not None:
        check_target(target)
        print(f"\n{next(section)}. Can you stop?  Target {pct(target)} per task, checked after every episode ({pct(conf)} confidence)")
        print("   This rule is built for checking as you go, so you can stop the moment a task is settled")
        print("   without making a lucky YES more likely. Each task is judged on its own episodes.")
        for name in ranked:
            found = {"YES": [], "NO": [], None: []}
            for task, outs in by_task(groups[name]).items():
                found[early_verdict(sum(outs), len(outs), target, conf)].append((task, sum(outs), len(outs)))
            name_line(name)
            print(f"{indent}Whole session, if its length was fixed before starting: {claim_verdict(*totals[name], target, conf)}")
            print(f"{indent}settled YES (clears {pct(target)}): {len(found['YES'])} task(s)    settled NO (below it): {len(found['NO'])}    keep going: {len(found[None])}")
            for task, s, n in sorted(found["NO"], key=lambda x: x[1] / x[2])[:5]:
                print(f"{indent}   below: {task}  {s} of {n}")
            rows = [(clean_tries_to_settle(s, n - s, target, conf), task, s, n) for task, s, n in found[None]]
            rows.sort(key=lambda r: (math.inf if r[0] is None else r[0], r[1]))
            shown = rows if args.all_tasks else rows[:5]
            for more, task, s, n in shown:
                need = "far from the target: it can't reach YES soon" if more is None else f"at least {more} more successes in a row to settle YES"
                print(f"{indent}   keep going: {task}  {s} of {n}, {need}")
            if len(shown) < len(rows):
                print(f"{indent}   ... and {len(rows) - len(shown)} more. Add --all-tasks to see them.")
        print(f"   (A task needs at least {MIN_TRIES_TO_SETTLE} episodes before it can settle. Per-task numbers assume")
        print("    each episode of a task had the same chance; the drift check above is there to catch when it didn't.)")

    print()
    if not several:
        print(f"To compare two policies: {run_as()} lebox runs/policy_a runs/policy_b")
    if target is None:
        print("To see which tasks are settled and which need more episodes, add --target 0.9 (or your own target).")


# ---------- ship: one verdict, and a page to print ----------

def happened(raw, line_no, column):
    """One cell of an event column: True, False, or None if blank. A count like 2 means it happened."""
    text = raw.strip().lower()
    if text == "":
        return None
    if text in YES | NO:
        return text in YES
    try:
        return float(text) > 0
    except ValueError:
        raise ValueError(f"line {line_no}: '{raw}' in column {column} is not a yes/no value (use 1 or 0)") from None


def count_rare(rows, columns, name):
    """(times, tries, "column" or "reason"), or None if the file can't say. Failure reasons can miss some, a column can't."""
    if name in columns and name != "reason":
        seen = [happened(r["cells"].get(name, ""), r.get("line", 0), name) for r in rows]
        seen = [v for v in seen if v is not None]
        if not seen:
            raise ValueError(f"the {name} column is empty. Put 1 or 0 in it for every try.")
        return sum(seen), len(seen), "column"
    if "reason" in columns:
        return sum(name in map(str.lower, split_reasons(r["reason"])) for r in rows), len(rows), "reason"
    return None


def parse_rare(items):
    """"collision" -> ("collision", None). "collision=0.02" or "collision=2%" -> ("collision", 0.02)."""
    out = {}
    for item in items:
        name, _, limit = item.partition("=")
        name, limit = name.strip().lower(), limit.strip()
        if not name:
            raise ValueError("--rare needs a name, e.g. --rare collision or --rare collision=0.02")
        if name in out:
            raise ValueError("--rare lists the same name twice")
        out[name] = None
        if not limit:
            continue
        try:
            out[name] = float(limit[:-1]) / 100 if limit.endswith("%") else float(limit)
        except ValueError:
            raise ValueError(f"--rare {item}: '{limit}' is not a number. Use e.g. {name}=0.02 or {name}=2%.") from None
        if not 0 < out[name] < 1:
            raise ValueError(f"--rare {item}: the limit must be between 0 and 1, e.g. {name}=0.02 or {name}=2%")
    return list(out.items())


def rare_events(rows, columns, rare, confidence):
    """Counts each rare failure and judges its limit. Returns (events, hints)."""
    events, hints = [], []
    for name, limit in rare:
        counted = count_rare(rows, columns, name)
        if counted is None:
            hints.append(f"No {name} column and no failure reasons in this file, so nothing can be said about {name}. Add a column called {name} (1 or 0 per try).")
            continue
        k, tries, source = counted
        verdict = settle = None
        if limit is not None:
            verdict = judge(tries - k, tries, 1 - limit, confidence)
            if source == "reason" and verdict != "NO":  # reasons only cover failed tries, so they can't prove it's rare
                verdict = "NOT YET"
                settle = f"Counting {name} from failure reasons can miss it, so this limit can't be met that way. Add a {name} column (1 or 0 for every try) to settle it."
            elif verdict == "NOT YET":
                settle = f"A new test of {tries_needed(1 - limit, 0, confidence):,} tries with no {name} would back up this limit."
        if source == "reason":
            hints.append(f"{name} is counted from the failure reason, which only records what someone wrote down for a failed try. "
                         f"It can undercount. For a true count add a column called {name} (1 or 0 per try).")
        elif tries < len(rows):
            hints.append(f"{len(rows) - tries} tries have no value in the {name} column and are left out of its count.")
        events.append({"name": name, "times": k, "tries": tries, "source": source, "limit": limit,
                       "worst": at_most(k, tries, confidence), "verdict": verdict, "settle": settle})
    return events, hints


def what_would_settle(s, n, target, confidence, verdict, unfinished):
    """The lines under "What would settle it"."""
    low = pct_floor(at_least(s, n, confidence))
    if unfinished and verdict != "NOT YET":
        return [f"Settled early, by the stopping rule that is safe to check after every try. The {unfinished} planned tries left were not needed."]
    if unfinished:
        return [f"Finish the plan: {unfinished} of {n + unfinished} planned tries are still to run.",
                "A plan stopped part-way has no verdict unless the any-time stopping rule (the one `howsure test` uses) has settled, and it has not."]
    if verdict == "YES":
        return [f"Settled. This data backs up any target up to {low}."]
    if verdict == "NO":
        return [f"Settled. Even in the lucky case the true rate is under {pct(target)}.", f"The highest target this data could back up today is {low}."]
    rate, fewest = s / n, tries_needed(target, 0, confidence)
    chance = chance_to_pass(fewest, 0, rate)
    lines = ["Don't add tries to this test until it says YES: that makes a lucky YES too likely. Run a new, planned test instead.",
             f"Fewest tries: a new test of {plan_words(fewest, 0)}."]
    if target < rate < 1:
        lines[1] += f" A robot truly at the measured {pct(rate)} would pass that {about(chance)} of the time."
    if rate == target:
        lines.append(f"The measured rate sits exactly on the target. The robot has to do better than {pct(target)} to ever prove it.")
    elif rate < target:
        lines.append(f"The measured {pct(rate)} is under the target, so a new test would most likely fail too. Improve the robot first.")
    elif rate < 1 and chance < 0.8:
        plan = easier_plan(target, rate, confidence)
        lines.append(f"For a better chance, allow failures: {plan_words(*plan)} would pass {about(chance_to_pass(*plan, rate))} of the time at that rate."
                     if plan else "For a better chance of passing, plan a longer test that allows some failures.")
    return lines


def why_this_verdict(s, n, target, confidence, success_verdict, events, unfinished):
    limited = [e for e in events if e["verdict"]]
    stopped = f"Stopped at {n} of {n + unfinished} planned tries"
    settled = f"{stopped}, because the stopping rule that is safe to check after every try had settled: the true success rate"
    sure = f"With {pct(confidence)} confidence the true success rate is"
    low, high = pct_floor(at_least(s, n, confidence), target), pct_ceil(at_most(s, n, confidence), target)
    if success_verdict == "NO":
        return f"{settled} is under the {pct(target)} target." if unfinished else f"{sure} at most {high}, which is under the {pct(target)} target."
    for e in limited:
        if e["verdict"] == "NO":
            return f"{e['name']} happened in {e['times']} of {e['tries']} tries, which is over the {pct(e['limit'])} limit even in the lucky case."
    if success_verdict == "NOT YET" and unfinished:
        return f"{stopped}, before the plan was finished and before the early-stopping rule had settled. There is no verdict until the plan is finished."
    if success_verdict == "NOT YET":
        return (f"The true success rate is at least {low} and at most {high} (each with {pct(confidence)} confidence). "
                f"The {pct(target)} target sits between the two, so these tests can't say yes or no yet.")
    still_open = [e for e in limited if e["verdict"] == "NOT YET"]
    names = ", ".join(e["name"] for e in still_open)
    if still_open and all(e["source"] == "reason" for e in still_open):
        return f"The success target is met, but the limit on {names} needs its own column: failure reasons alone can miss it."
    if still_open:
        return f"The success target is met, but there are not enough tries yet to back up the limit on: {names}."
    why = f"{settled} clears the {pct(target)} target." if unfinished else f"{sure} at least {low}, which clears the {pct(target)} target."
    return why + (" Every rare-failure limit is met too." if limited else "")


def ship_facts(rows, columns, brain, target, confidence, rare, unfinished=0):
    """Everything the ship report says, worked out once so the terminal and the page can't disagree."""
    n, s = len(rows), sum(r["ok"] for r in rows)
    success_verdict = judge(s, n, target, confidence)
    if unfinished:  # stopping part-way needs the rule that allows peeking
        success_verdict = early_verdict(s, n, target, early_stop_confidence(confidence)) or "NOT YET"
    settle = what_would_settle(s, n, target, confidence, success_verdict, unfinished)
    events, hints = rare_events(rows, columns, rare, confidence)

    limited = [e for e in events if e["verdict"]]
    if limited:
        settle = [f"Success target: {line}" for line in settle]
    for e in limited:
        said = {"YES": "settled as YES.", "NOT YET": e["settle"], "NO": f"settled as NO. It happens too often for a {pct(e['limit'])} limit."}
        settle.append(f"{e['name']} limit: {said[e['verdict']]}")
    verdicts = {success_verdict} | {e["verdict"] for e in limited}

    failures = [r["reason"] for r in rows if not r["ok"]]
    reasons, several = count_reasons(failures) if any(failures) else ({}, False)
    drift = None
    if "line" in rows[0]:  # lerobot-eval doesn't save the order
        ordered, order_by = in_run_order(rows)
        drift = drift_check([r["ok"] for r in ordered], confidence)
        if drift:
            drift["order_by"] = order_by
    spots = tally((r["spot"], r["ok"]) for r in rows if r["spot"])
    weak = sorted((kv for kv in spots.items() if share(kv[1]) < 1), key=lambda kv: (share(kv[1]), kv[0]))
    return {
        "brain": brain, "tries": n, "successes": s, "target": target, "confidence": confidence, "unfinished": unfinished,
        "low": at_least(s, n, confidence), "high": at_most(s, n, confidence), "success_verdict": success_verdict,
        "verdict": "NO" if "NO" in verdicts else "NOT YET" if "NOT YET" in verdicts else "YES",
        "why": why_this_verdict(s, n, target, confidence, success_verdict, events, unfinished),
        "settle": settle, "events": events, "hints": hints, "drift": drift,
        "reasons": sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0])), "several_reasons": several,
        "spots": weak if len(spots) > 1 else [], "spot_count": len(spots), "spot_word": "task" if "(tasks)" in columns else "spot",
    }


DISCLAIMER = "Tested under these conditions only. This is evidence about reliability, not a safety certification."

SHIP_CSS = """
:root { --surface:#ffffff; --panel:#f6f6f4; --line:#deded9; --text:#191919; --muted:#666666;
        --band:#2f6fd0; --good:#0aac23; --warning:#fbb315; --critical:#dc3c3d; }
@media (prefers-color-scheme: dark) { :root { --surface:#191919; --panel:#232323; --line:#3a3a3a;
        --text:#efefef; --muted:#9c9c9c; --band:#6ea0ee; } }
@media print { :root { --surface:#ffffff; --panel:#f6f6f4; --line:#deded9; --text:#191919; --muted:#666666; --band:#2f6fd0; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--surface); color:var(--text);
       font: 15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
main { max-width: 760px; margin: 0 auto; padding: 28px 24px 20px; }
h1 { font-size: 22px; margin: 0 0 2px; }
h2 { font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin: 22px 0 8px; }
.meta { color: var(--muted); font-size: 13px; }
.verdict { display:flex; gap:16px; align-items:center; margin-top:18px; padding:16px 18px;
           background:var(--panel); border-left:8px solid var(--status); border-radius:6px; }
.badge { flex:none; width:52px; height:52px; border-radius:50%; background:var(--status);
         color:var(--onstatus); font-size:28px; font-weight:700; display:flex; align-items:center; justify-content:center; }
.verdict b { display:block; font-size:34px; line-height:1.1; }
.verdict span { display:block; margin-top:4px; }
.tiles { display:grid; grid-template-columns: repeat(3, 1fr); gap:12px; }
.tile { background:var(--panel); border-radius:6px; padding:12px 14px; }
.tile small { display:block; color:var(--muted); font-size:12px; }
.tile strong { display:block; font-size:26px; line-height:1.2; }
svg { display:block; width:100%; height:auto; margin-top:12px; }
svg text { fill: var(--text); font: 13px system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
svg .quiet { fill: var(--muted); }
table { width:100%; border-collapse:collapse; font-size:14px; }
th { text-align:left; vertical-align:bottom; font-weight:600; color:var(--muted); font-size:12px; padding:4px 18px 4px 0; border-bottom:1px solid var(--line); }
td { padding:5px 18px 5px 0; border-bottom:1px solid var(--line); vertical-align:top; }
td.num, th.num { text-align:right; font-variant-numeric: tabular-nums; white-space:nowrap; }
ul { margin:0; padding-left:20px; }
h1 { overflow-wrap: anywhere; } td, li, .meta, .verdict span { overflow-wrap: break-word; }
.pair { display:grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 0 28px; }
.pair section { min-width:0; } .pair th.num { white-space:normal; } .pair td:last-child, .pair th:last-child { padding-right:0; }
@media (max-width: 560px) { .tiles { grid-template-columns: 1fr; } td.num, th.num { white-space: normal; }
  .verdict { flex-direction: column; align-items: flex-start; } .verdict b { font-size: 28px; } }
.note { color:var(--muted); font-size:13px; margin:6px 0 0; }
.note b { color:var(--text); }
footer { margin-top:22px; padding-top:10px; border-top:1px solid var(--line); color:var(--muted); font-size:12px; }
footer b { color:var(--text); }
.audit { margin-top:6px; overflow-wrap:anywhere; }
.audit code { font: inherit; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; color:var(--text); }
@page { margin: 11mm; }
@media print {
  body { font-size: 12px; line-height: 1.38; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  main { padding: 0; max-width: none; }
  h1 { font-size: 19px; } h2 { margin: 8px 0 3px; }
  .verdict { margin-top: 10px; padding: 10px 14px; } .verdict b { font-size: 27px; }
  .badge { width: 42px; height: 42px; font-size: 23px; }
  .tile { padding: 8px 12px; } .tile strong { font-size: 21px; }
  svg { margin-top: 4px; max-width: 470px; } table { font-size: 12.5px; } td { padding: 2px 10px 2px 0; }
  .note { font-size: 11.5px; margin-top: 3px; } footer { margin-top: 9px; padding-top: 6px; font-size: 10.5px; line-height: 1.3; }
  .audit { margin-top: 3px; }
  .pair { grid-template-columns: 1fr 1fr; }
  .verdict, .tiles, table, ul, footer { break-inside: avoid; }
}
"""

STATUS_LOOK = {  # colour, text colour, mark: never the colour alone
    "YES": ("var(--good)", "#ffffff", "&#10003;"),
    "NOT YET": ("var(--warning)", "#0b0b0b", "?"),
    "NO": ("var(--critical)", "#ffffff", "&#10005;"),
}


def spot_note(facts):
    failing, word = len(facts["spots"]), facts["spot_word"]
    clean = facts["spot_count"] - failing
    note = f"{failing - 5} more {word}s with failures are not shown. " if failing > 5 else ""
    if clean:
        note += f"The other {clean} {word}{'s' if clean != 1 else ''} succeeded every time. "
    return note + f"Few tries per {word}: use this to see where to look, not to prove anything."


def range_picture(facts):
    """A strip from 0% to 100% showing where the true rate could be, with the target marked on it."""
    e = html.escape
    left, span, y = 12, 576, 46

    def x(rate):
        return left + span * rate

    low, high, target = facts["low"], facts["high"], facts["target"]
    measured = facts["successes"] / facts["tries"]
    low_text, high_text = pct_floor(low, target), pct_ceil(high, target)
    target_anchor = "start" if x(target) < 70 else "end" if x(target) > 530 else "middle"
    low_anchor, high_anchor = ("start" if x(v) < 300 else "end" for v in (low, high))
    ticks = "".join(
        f'<line x1="{x(t):.1f}" y1="{y + 15}" x2="{x(t):.1f}" y2="{y + 20}" stroke="var(--line)" stroke-width="1"/>'
        f'<text class="quiet" x="{x(t):.1f}" y="{y + 33}" text-anchor="{anchor}">{int(t * 100)}%</text>'
        for t, anchor in ((0, "start"), (0.25, "middle"), (0.5, "middle"), (0.75, "middle"), (1, "end"))
    )
    summary = f"True success rate between {low_text} and {high_text}; measured {pct(measured)}; target {pct(target)}."
    return (
        f'<svg viewBox="0 0 600 122" role="img" aria-label="{e(summary)}">'
        f'<rect x="{left}" y="{y}" width="{span}" height="14" rx="4" fill="var(--panel)" stroke="var(--line)"/>'
        f'<rect x="{x(low):.1f}" y="{y}" width="{max(x(high) - x(low), 3):.1f}" height="14" rx="4" fill="var(--band)">'
        f"<title>Where the true success rate could be: {e(low_text)} to {e(high_text)}</title></rect>"
        f'<circle cx="{x(measured):.1f}" cy="{y + 7}" r="6" fill="var(--text)" stroke="var(--surface)" stroke-width="2">'
        f'<title>Measured: {facts["successes"]} of {facts["tries"]} = {e(pct(measured))}</title></circle>'
        f'<line x1="{x(target):.1f}" y1="{y - 12}" x2="{x(target):.1f}" y2="{y + 26}" stroke="var(--text)" stroke-width="2">'
        f"<title>Target: {e(pct(target))}</title></line>"
        f'<text x="{x(target):.1f}" y="{y - 18}" text-anchor="{target_anchor}" font-weight="600">target {e(pct(target))}</text>'
        f"{ticks}"
        f'<text x="{x(low):.1f}" y="{y + 54}" text-anchor="{low_anchor}">at least {e(low_text)}</text>'
        f'<text x="{x(high):.1f}" y="{y + 70}" text-anchor="{high_anchor}">at most {e(high_text)}</text>'
        "</svg>"
        '<p class="note">Band: where the true success rate could be. Dot: measured. Line: target. '
        "YES needs the whole band on or right of the line.</p>"
    )


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def file_name(path):
    """No folders: they can hold a person's name."""
    return os.path.basename(os.path.abspath(path))


def file_fingerprint(path):
    """Start of the file's SHA-256, so anyone with the file can check the report was made from it."""
    with open(find_eval_info(path) if os.path.isdir(path) else path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


def ship_audit(args):
    """What a reader needs to check a ship report."""
    parts = ["python", "howsure.py"]
    if args.confidence != 0.95:
        parts += ["--confidence", f"{args.confidence:g}"]
    parts += ["ship", file_name(args.file), "--target", f"{args.target:g}"]
    if args.brain:
        parts += ["--brain", args.brain]
    for item in args.rare or []:
        parts += ["--rare", item]
    return {"version": VERSION, "made": now(), "file": file_name(args.file), "fingerprint": file_fingerprint(args.file), "command": shlex.join(parts)}


def ship_page(facts, source, conditions, audit=None, target_from=""):
    """The report as one HTML file that prints on one page."""
    e = html.escape
    conf, target, n, s = facts["confidence"], facts["target"], facts["tries"], facts["successes"]
    colour, on_colour, mark = STATUS_LOOK[facts["verdict"]]
    tries_run = f"{n} of {n + facts['unfinished']} planned tries run" if facts["unfinished"] else f"{n} tries"
    out = []

    def note(text):
        out.append(f'<p class="note">{text}</p>')

    def table(heads, rows):
        """Each head and cell is (text, is it a number?)."""
        def line(tag, cells):
            return "<tr>" + "".join(f'<{tag} class="num">{e(text)}</{tag}>' if number else f"<{tag}>{e(text)}</{tag}>" for text, number in cells) + "</tr>"
        out.append("<table>" + line("th", heads))
        out.extend(line("td", cells) for cells in rows)
        out.append("</table>")

    def tile(top, value, below):
        out.append(f'<div class="tile"><small>{top}</small><strong>{e(value)}</strong><small>{below}</small></div>')

    out += [
        "<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Ship report: {e(facts['brain'])}</title>", f"<style>{SHIP_CSS}</style></head><body><main>",
        f"<h1>Ship report: {e(facts['brain'])}</h1>",
        f'<div class="meta">{e(file_name(source))} &middot; {tries_run} &middot; {datetime.date.today().isoformat()} &middot; {pct(conf)} confidence</div>',
        f'<div class="meta">Conditions: {e(conditions or "not recorded")}</div>',
        f'<div class="meta">Target set by: {e(target_from or "not recorded")}</div>',
        f'<div class="verdict" style="--status:{colour}; --onstatus:{on_colour}"><div class="badge" aria-hidden="true">{mark}</div>'
        f"<div><b>{facts['verdict']}</b><span>Target: at least {pct(target)} success. {e(facts['why'])}</span></div></div>",
    ]
    note(f"<b>{DISCLAIMER}</b>")
    missing = [what for what, said in (("the test conditions", conditions), ("who set the target", target_from)) if not said]
    if missing:
        note(f"Not recorded: {' and '.join(missing)}. Without {'them' if len(missing) > 1 else 'it'}, a reader can't tell what this verdict covers.")
    drift = facts.get("drift")
    if drift and drift["moved"]:
        note(f"<b>Heads up: {e(drift_line(drift))}</b> Order used: {e(drift['order_by'])}.")
    out += ["<h2>Success</h2>", '<div class="tiles">']
    tile("Measured", pct(s / n), f"{s} of {n} tries")
    tile("True rate is at least", pct_floor(facts["low"], target), "the unlucky case")
    tile("True rate is at most", pct_ceil(facts["high"], target), "the lucky case")
    out += ["</div>", range_picture(facts)]
    if drift and not drift["moved"]:
        note(e(drift_line(drift)))
    out += ["<h2>What would settle it</h2>", "<ul>" + "".join(f"<li>{e(line)}</li>" for line in facts["settle"]) + "</ul>"]
    if facts["events"] or facts["hints"]:
        out.append("<h2>Rare failures</h2>")
    if facts["events"]:
        table([("What", False), ("Seen", True), ("Could be as high as", True), ("Limit", False)],
              [[(ev["name"], False), (f"{ev['times']} of {ev['tries']} = {pct(ev['times'] / ev['tries'])}", True), (pct_ceil(ev["worst"]), True),
                ("none set" if ev["limit"] is None else f"at most {pct(ev['limit'])}: {ev['verdict']}", False)] for ev in facts["events"]])
    for hint in facts["hints"]:
        note(e(hint))
    out.append('<div class="pair">')
    if facts["reasons"]:
        several, hidden = facts.get("several_reasons"), len(facts["reasons"]) - 5
        out.append(f"<section><h2>Why it failed ({n - s} failed tries)</h2>")
        table([("What went wrong" if several else "First thing that went wrong", False), ("Seen, of all tries", True), ("Could be as high as", True)],
              [[(reason, False), (f"{k} of {n} = {pct(k / n)}", True), (pct_ceil(at_most(k, n, conf)), True)] for reason, k in facts["reasons"][:5]])
        if hidden > 0:
            note(f"{hidden} less common reasons are not shown.")
        if several:
            note(f"Some tries list more than one reason, so the rows add up to more than the {n - s} failed tries.")
        out.append("</section>")
    if facts["spots"]:
        word = facts["spot_word"]
        out.append(f"<section><h2>Weakest {word}s ({facts['spot_count']} tested)</h2>")
        table([(word.capitalize(), False), ("Succeeded", True)], [[(spot, False), (f"{a} of {b} = {pct(a / b)}", True)] for spot, (a, b) in facts["spots"][:5]])
        note(e(spot_note(facts)))
        out.append("</section>")
    out += [
        "</div>", "<footer>",
        "How to read it: YES means that even in the unlucky case the true rate clears the target. NO means that even in the "
        "lucky case it does not. NOT YET means the target is in between. Each bound is an exact "
        f"one-sided binomial bound at {pct(conf)} confidence. It assumes every try had the same chance of success and no try "
        "affected another; where that is not true, the real range is wider. Made with howsure.",
    ]
    if audit:
        out.append(f'<div class="audit">Audit: howsure {audit["version"]} &middot; made {audit["made"]} &middot; data file {e(audit["file"])}, '
                   f'SHA-256 starts {audit["fingerprint"]} &middot; to check, run: <code>{e(audit["command"])}</code></div>')
    out += ["</footer>", "</main></body></html>"]
    return "\n".join(out)


def cmd_ship(args):
    check_target(args.target)
    conf, target, blanks = args.confidence, args.target, []
    rows, columns = read_rows(args.file, blanks)
    brain, rows = one_brain(rows, args.file, args.brain, "A ship report is about one")
    rare = parse_rare(args.rare or [])
    for name, _ in rare:
        if name not in columns and "reason" not in columns:
            raise ValueError(f"--rare {name}: this file has no {name} column and no failure reasons to count it from")
    if not rare and columns - {"(tasks)"}:
        rare = [("collision", None)]
    unfinished = sum(whose == brain for _, whose in blanks)
    facts = ship_facts(rows, columns, brain, target, conf, rare, unfinished)
    n, s, drift, section = facts["tries"], facts["successes"], facts["drift"], itertools.count(1)

    print(f"SHIP REPORT: {args.file}  ({brain}, {n} tries, {pct(conf)} confidence)")
    print(f"\nVerdict: {facts['verdict']}")
    print(f"Target:  at least {pct(target)} success")
    print(f"Set by:  {args.target_from or 'not recorded (add --target-from to say who chose this target and why)'}")
    print(f"Why:     {facts['why']}")
    print(f"\n{next(section)}. Success")
    print(f"   Measured:  {s} of {n} = {pct(s / n)}")
    print(f"   At least:  {pct_floor(facts['low'], target)}   (the unlucky case)")
    print(f"   At most:   {pct_ceil(facts['high'], target)}   (the lucky case)")
    if n < 20:
        print("   Under 20 tries: the range is very wide, so almost any target will come out NOT YET.")
    if drift:
        print(f"   Drift:     {'HEADS UP. ' if drift['moved'] else ''}{drift_line(drift)}")
        if drift["moved"]:
            print(f"              (Tries taken in {drift['order_by']}. If that is not the order they were run in, ignore this.)")
    print(f"\n{next(section)}. What would settle it")
    for line in facts["settle"]:
        print(f"   {line}")
    if facts["events"] or facts["hints"]:
        print(f"\n{next(section)}. Rare failures")
        for ev in facts["events"]:
            limit = "" if ev["limit"] is None else f"   limit {pct(ev['limit'])}: {ev['verdict']}"
            print(f"   {ev['name']}: {ev['times']} of {ev['tries']} tries = {pct(ev['times'] / ev['tries'])}   could be as high as {pct_ceil(ev['worst'])}{limit}")
            if ev["settle"]:
                print(f"      {ev['settle']}")
        for hint in facts["hints"]:
            print(f"   ({hint})")
    if facts["reasons"]:
        print(f"\n{next(section)}. Why it failed  ({n - s} failed tries)")
        for reason, k in facts["reasons"][:5]:
            print(f"   {reason:<20} {k:>4} of {n} tries = {pct(k / n):>6}   could be as high as {pct_ceil(at_most(k, n, conf))}")
        if len(facts["reasons"]) > 5:
            print(f"   ... and {len(facts['reasons']) - 5} less common reasons.")
        if facts["several_reasons"]:
            print(f"   (Some tries list more than one reason, so these add up to more than the {n - s} failed tries.)")
    if facts["spots"]:
        shown, word = facts["spots"][:5], facts["spot_word"]
        wide = max(10, *(len(spot) for spot, _ in shown))
        print(f"\n{next(section)}. Weakest {word}s  ({facts['spot_count']} {word}s tested)")
        for spot, (a, b) in shown:
            print(f"   {spot:<{wide}} {a} of {b} = {pct(a / b)}")
        print(f"   ({spot_note(facts)})")
    print()
    if unfinished:
        print(f"Note: {unfinished} planned tries are not filled in yet (left out above).")
    print(DISCLAIMER)
    audit = ship_audit(args)
    print(f"Audit: howsure {audit['version']}, {audit['file']} SHA-256 starts {audit['fingerprint']}.")
    if args.out.lower() != "none":
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(ship_page(facts, args.file, args.conditions, audit, args.target_from))
        print(f"Wrote {args.out}: a one-page version you can open in a browser and print.")


# ---------- log and check: is the newest version worse than the last one? ----------

def look_bar(confidence, look):
    """
    What p has to get under on the 1st, 2nd, 3rd... look at the same two versions. Every extra look is another
    chance for luck, so the 5% is shared out: 0.04, 0.005, 0.0025, 0.00125... which never adds up to more than 0.05.
    """
    alpha = 1 - confidence
    return alpha * 0.8 if look <= 1 else alpha * (1 - 0.8) / 2 ** (look - 1)


def match_tries(old, new):
    """
    Pair each old try with the new try on the same setup. Tries are (worked?, setup, reason). Returns (pairs or
    None, how many line up). If a setup was run several times, 1st goes with 1st, 2nd with 2nd...
    """
    if any(key is None for _, key, _ in old + new):
        return None, 0
    old_count, new_count = Counter(key for _, key, _ in old), Counter(key for _, key, _ in new)
    lined_up = sum((old_count & new_count).values())
    if old_count != new_count:
        return None, lined_up
    waiting = {}
    for ok, key, _ in old:
        waiting.setdefault(key, []).append(ok)
    return [(waiting[key].pop(0), ok) for ok, key, _ in new], lined_up


def count_of(tries):
    return sum(1 for ok, _, _ in tries if ok), len(tries)


def check_facts(old, new, confidence=0.95, margin=0.1, look=1, plan=True):
    """
    WORSE, BETTER, NO REAL CHANGE or CAN'T TELL YET, with the numbers behind it. NO REAL CHANGE needs the whole
    range for the gap to be inside +/- margin. `need` (tries each to catch a change of `margin`) is slow, plan=False skips it.
    """
    if not old or not new:
        raise ValueError("each version needs at least one try")
    if not 0 < margin < 1:
        raise ValueError("--margin must be between 0 and 1, e.g. 0.1 for 10 points")
    was, now_ = count_of(old), count_of(new)
    bar = look_bar(confidence, look)
    pairs, lined_up = match_tries(old, new)
    only_old = only_new = need = start = end = None
    if pairs is None:
        p, can_ever = fisher_two_sided(*now_, *was), smallest_p(now_[1], was[1]) < bar
    else:
        _, only_old, only_new, _ = split_pairs(pairs)
        p, can_ever = matched_luck(only_old, only_new), 2 / 2 ** len(pairs) < bar
    gap = gap_range(*now_, *was, 1 - bar)
    if p < bar:
        verdict = "BETTER" if share(now_) > share(was) else "WORSE"
    elif -margin < gap[1] and gap[2] < margin:
        verdict = "NO REAL CHANGE"
    else:
        verdict = "CAN'T TELL YET"
        start = min(max(share(was), 0.01), 0.99)
        end = min(max(start - margin if start - margin >= 0.01 else start + margin, 0.01), 0.99)
        if plan and start != end:  # they'll be looking again, so use the next look's bar
            need = tries_to_compare(start, end, 1 - look_bar(confidence, look + 1))[0]
    return {"old": was, "new": now_, "pairs": pairs, "lined_up": lined_up, "only_old": only_old, "only_new": only_new, "p": p, "bar": bar,
            "look": look, "gap": gap, "margin": margin, "need": need, "need_from": start, "need_to": end, "can_ever": can_ever, "verdict": verdict}


def read_tries(path, brain=None, match=None):
    """
    One version's test. Returns ([[worked?, setup, reason]], what the setup came from, brain). The setup is the
    `match` columns, or the first of MATCH_COLS in the file. lerobot-eval runs use task and seed.
    """
    if is_lerobot(path):
        if match:
            raise ValueError("--match is for CSV files. lerobot-eval runs are matched by task and seed.")
        episodes, _ = read_lerobot(path)
        seeded = all(has_seed(seed) for _, _, _, seed in episodes)
        return [[ok, f"{task} / seed {seed}" if seeded else None, ""] for task, ok, _, seed in episodes], "task and seed" if seeded else "", run_name(path)
    rows, columns = read_rows(path)
    brain, rows = one_brain(rows, path, brain, "A version is one of them")
    cols = [c.lower() for c in match] if match else [c for c in MATCH_COLS if c in columns][:1]
    for c in cols:
        if c not in columns:
            raise ValueError(f"--match {c}: {path} has no column called {c}")
    keyed = bool(cols) and all(r["cells"].get(c) for r in rows for c in cols)
    if match and not keyed:
        raise ValueError(f"--match {', '.join(cols)}: some rows of {path} have that cell empty, so tries can't be matched")
    return [[r["ok"], " / ".join(r["cells"][c] for c in cols) if keyed else None, r["reason"]] for r in rows], ", ".join(cols) if keyed else "", brain


def load_history(path):
    if not os.path.exists(path):
        return {"versions": [], "checks": []}
    with open(path, encoding="utf-8") as f:
        try:
            history = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f"{path} is not a howsure history file ({e})") from None
    if not isinstance(history, dict) or not isinstance(history.get("versions"), list):
        raise ValueError(f"{path} is not a howsure history file")
    history.setdefault("checks", [])
    return history


def save_history(path, history):
    """One version or check per line. Saved to a spare file first, so a crash can't break the history."""
    history["made_by"] = f"howsure {VERSION}"

    def block(items):
        return "".join(f"  {json.dumps(item)},\n" for item in items)[:-2] + "\n" if items else ""

    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(f'{{\n "made_by": {json.dumps(history["made_by"])},\n "versions": [\n{block(history["versions"])} ],\n "checks": [\n{block(history["checks"])} ]\n}}\n')
    os.replace(path + ".tmp", path)


def find_version(history, name):
    return next((v for v in history["versions"] if v["name"] == name), None)


def tries_fingerprint(*tests):
    """Changes whenever any try does, to tell a new look from a repeat."""
    text = json.dumps([[[bool(ok), key] for ok, key, _ in tries] for tries in tests])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def cmd_log(args):
    history, book = load_history(args.history), args.history
    tries, matched_by, brain = read_tries(args.file, args.brain, parse_list(args.match) if args.match else None)
    name = (args.name or "").strip() or (brain if brain != "all" else "") or os.path.splitext(file_name(args.file))[0]
    s, n = count_of(tries)
    entry = {"name": name, "logged": now(), "file": file_name(args.file), "fingerprint": file_fingerprint(args.file), "matched_by": matched_by,
             "tries": [[int(ok), key, reason] for ok, key, reason in tries]}
    old = find_version(history, name)
    result = f"{name}: {s} of {n} = {pct(s / n)}  ({probably(s, n, args.confidence)})"
    if old is None:
        history["versions"].append(entry)
        print(f"Logged {result}")
    elif tries_fingerprint(old["tries"]) == tries_fingerprint(tries):
        print(f"{name} is already in {book} with these same {n} tries. Nothing changed.")
        return
    elif not args.update:
        raise ValueError(f"{name} is already in {book} with {len(old['tries'])} tries. To add tries to that version, "
                         f"log the bigger file again with --update. For a new version, pick a new --name.")
    else:
        print(f"Updated {result}. It had {len(old['tries'])} tries before.")
        entry["first_logged"] = old.get("first_logged", old["logged"])
        old.clear()
        old.update(entry)
    save_history(book, history)
    if matched_by:
        print(f"Each try is tagged with its {matched_by}, so a later version run on the same ones is compared try by try.")
    else:
        print("No seed, placement or spot column found, so tries can't be matched with another version's. "
              "(Add one, or name yours with --match, and the check gets sharper.)")
    count = len(history["versions"])
    if count == 1:
        print(f"This is the first version in {book}. Log the next one, then run: {run_as()} check")
    else:
        print(f"{count} versions in {book}. To compare this one with the one before: {run_as()} check")


def versions_to_check(history, args):
    versions = history["versions"]
    if not versions:
        raise ValueError(f"no versions in {args.history} yet. Log a test first: {run_as()} log results.csv --name v1")
    for name in (args.new, args.against):
        if name and not find_version(history, name):
            raise ValueError(f"no version called '{name}' in {args.history}. It has: {', '.join(v['name'] for v in versions)}")
    new = find_version(history, args.new) if args.new else versions[-1]
    if not args.against and new is versions[0]:
        raise ValueError(f"{new['name']} is the first version in {args.history}, so there is nothing to check it against. "
                         f"Log another version, or name one with --against")
    old = find_version(history, args.against) if args.against else versions[versions.index(new) - 1]
    if old is new:
        raise ValueError("a version can't be checked against itself")
    return old, new


def cmd_check(args):
    conf, history = args.confidence, load_history(args.history)
    old, new = versions_to_check(history, args)
    a, b = old["name"], new["name"]
    pair, state = sorted([a, b]), tries_fingerprint(old["tries"], new["tries"])
    seen = list(dict.fromkeys(c.get("state") for c in history["checks"] if c.get("pair") == pair))
    look = seen.index(state) + 1 if state in seen else len(seen) + 1
    facts = check_facts(old["tries"], new["tries"], conf, args.margin, look)
    bar, p, pairs, verdict = facts["bar"], facts["p"], facts["pairs"], facts["verdict"]
    margin = pct(args.margin)[:-1]

    print(f"Checking {b} against {a}\n")
    width, count_width = max(len(a), len(b)), max(len("{} of {}".format(*facts[k])) for k in ("old", "new"))
    for name, when, (s, n) in ((a, "(before)", facts["old"]), (b, "(now)", facts["new"])):
        print(f"   {name:<{width}}  {when:<8}  {f'{s} of {n}':<{count_width}} = {pct(s / n):>6}   {probably(s, n, conf)}")
    gap, lo, hi = facts["gap"]
    print(f"   Change: {points(gap)} percentage points  (probably {points(lo)} to {points(hi)})\n")
    says = gap_line(p, bar, f"{b} were no different from {a}")
    if pairs is not None:
        both, only_old, only_new, neither = split_pairs(pairs)
        print(f"   Both versions ran the same {len(pairs)} tries (matched by {new.get('matched_by') or 'setup'}), so each try is compared with its twin.")
        print(f"   Both worked: {both}    Both failed: {neither}    Only {a} worked: {only_old}    Only {b} worked: {only_new}")
        print(f"   {says}  (matched tries)")
    else:
        if facts["lined_up"]:
            print(f"   Only {facts['lined_up']} tries share a setup, so they can't be matched one to one. Every try is treated as independent.")
        else:
            print("   The two tests can't be matched try by try, so every try is treated as independent.")
        print(f"   {says}")
    if look > 1:
        print(f"   This is look {look} at these two versions, so the bar is stricter: p has to be under {bar:g}, not {look_bar(conf, 1):g}.")
        print("   (Each extra look is one more chance for luck to look like a real change.)")
    else:
        print(f"   To count as a real change, p has to be under {bar:g}.")

    print(f"\nVerdict: {verdict}. " + {
        "WORSE": f"{b} is worse than {a}.",
        "BETTER": f"{b} is better than {a}.",
        "NO REAL CHANGE": f"If {b} differs from {a} at all, it is probably by less than {margin} points.",
        "CAN'T TELL YET": f"A gap this size could be luck, and a real {margin}-point change could be hiding in it.",
    }[verdict])
    if verdict == "CAN'T TELL YET" and not facts["can_ever"]:
        print("   These tests are too small to show a real change even if one version always worked and the other never did.")
    if facts["need"]:
        way = "drop" if facts["need_to"] < facts["need_from"] else "rise"
        print(f"   To catch a {margin}-point {way} from {pct(facts['need_from'])}, plan about {facts['need']:,} tries of each version "
              f"(you have {facts['old'][1]} and {facts['new'][1]}).")
        print("   Add tries, log the bigger files with --update, and check again. Looking again is allowed: the bar gets stricter each time.")

    if state not in seen:
        history["checks"].append({"pair": pair, "new": b, "old": a, "state": state, "look": look, "when": now(),
                                  "tries": [facts["old"][1], facts["new"][1]], "p": p, "bar": round(bar, 12), "verdict": verdict})
        save_history(args.history, history)
    if verdict == "WORSE":
        sys.exit(1)


# ---------- tasks: a test made of many tasks, and which gaps between policies are clear ----------

def read_tasks(path):
    """Returns ({policy: {task: (successes, tries)}}, tasks in file order, {task: group})."""
    header, table, _ = read_table(path)
    cols = {name: pick_column(header, options) for name, options in TASK_FILE_COLS.items()}
    missing = [name for name in cols if not cols[name] and name != "group"]
    if missing:
        raise ValueError(f"{path}: no column for {', '.join(missing)}. Needed: task, policy, successes, tries (and optionally group or robot).")
    data, groups = {}, {}
    for line, row in table:
        task, policy = cell(row, cols["task"]), cell(row, cols["policy"])
        if not task and not policy:
            continue
        try:
            s, n = int(row[cols["successes"]]), int(row[cols["tries"]])
        except (TypeError, ValueError):
            raise ValueError(f"{path} line {line}: successes and tries must be whole numbers") from None
        check_counts(s, n, f"{path} line {line}: ")
        if task in data.setdefault(policy, {}):
            raise ValueError(f"{path} line {line}: {policy} already has a row for task {task!r}")
        data[policy][task] = (s, n)
        groups[task] = cell(row, cols["group"])
    if not data:
        raise ValueError(f"{path}: no rows")
    return data, list(groups), groups


def cmd_tasks(args):
    data, order, groups = read_tasks(args.file)
    conf, alpha = args.confidence, 1 - args.confidence
    shared = [t for t in order if all(t in rows for rows in data.values())]
    left_out = len(order) - len(shared)
    if len(shared) < 2:
        raise ValueError("need at least 2 tasks that every policy ran")

    def total(policy, tasks):
        return tuple(map(sum, zip(*(data[policy][t] for t in tasks))))

    rates = {p: [share(rows[t]) for t in shared] for p, rows in data.items()}
    ranked = sorted(data, key=lambda p: -sum(rates[p]))
    once = all(data[p][t][1] == 1 for p in data for t in shared)
    several, width, section = len(ranked) > 1, max(map(len, ranked)), itertools.count(1)

    print(f"TASKS: {args.file}  ({len(shared)} tasks, {len(ranked)} {'policies' if several else 'policy'}, {pct(conf)} confidence)")
    if left_out:
        print(f"Note: {left_out} {'task was' if left_out == 1 else 'tasks were'} left out because not every policy ran {'it' if left_out == 1 else 'them'}.")
    print(f"\n{next(section)}. Each policy")
    for p in ranked:
        s, n = total(p, shared)
        lo, hi = success_range(s, n, conf)
        _, t_lo, t_hi = tasks_range(rates[p], conf)
        print(f"   {p:<{width}}  {s} of {n} = {pct(s / n)}")
        print(f"   {'':<{width}}  " + (f"probably {pct(lo)} to {pct(hi)}" if once else
                                      f"on these exact tasks: {pct(lo)} to {pct(hi)}     on tasks like these: {pct(t_lo)} to {pct(t_hi)}"))
    if once:
        print(f"   Every task was tried once, so the {len(shared)} tries are separate and one range covers both questions.")
    else:
        print("   'These exact tasks' pools every episode. 'Tasks like these' counts each task once, because episodes")
        print("   on one task are not separate evidence about other tasks. For a claim about new tasks, use the second.")

    if several:
        pairs = list(itertools.combinations(ranked, 2) if args.all_pairs else zip(ranked, ranked[1:]))
        print(f"\n{next(section)}. Which gaps are clear ({'every pair' if args.all_pairs else 'neighbours in the ranking'}, same tasks, task by task)")
        clear = 0
        for a, b in pairs:
            counts = [(*data[a][t], *data[b][t]) for t in shared]
            if all(an == bn for _, an, _, bn in counts):
                diffs = [a_s - b_s for a_s, _, b_s, _ in counts]
            else:  # compare rates, on a scale that keeps them whole numbers
                scale = math.prod({n for _, an, _, bn in counts for n in (an, bn)})
                diffs = [a_s * (scale // an) - b_s * (scale // bn) for a_s, an, b_s, bn in counts]
            p = signflip_p(diffs)
            clear += p < alpha
            verdict = "CLEAR" if p < alpha else "CAN'T TELL"
            ahead, behind = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
            gap = mean([x - y for x, y in zip(rates[a], rates[b])])
            print(f"   {a} vs {b}: {pct(abs(gap))[:-1]} points apart   {verdict}")
            print(f"      task by task: {a} ahead on {ahead}, behind on {behind}, level on {len(diffs) - ahead - behind}")
            print(f"      {gap_line(p, alpha, 'they were equally good on tasks like these')}")
            if not once:
                pooled = fisher_two_sided(*total(a, shared), *total(b, shared))
                print(f"      Pooling every episode instead gives {how_often(pooled, alpha)}. That only speaks for these exact tasks."
                      + (" It gives the other verdict here." if (pooled < alpha) != (p < alpha) else ""))
        print(f"   {clear} of {len(pairs)} {'gap' if len(pairs) == 1 else 'gaps'} {'is' if clear == 1 or len(pairs) == 1 else 'are'} clear.")

    names = list(dict.fromkeys(groups[t] for t in shared))
    if len(set(groups.values())) > 1:
        members = {g: [t for t in shared if groups[t] == g] for g in names}
        cells = {g: ["{} of {}".format(*total(p, members[g])) for p in ranked] for g in names}
        widths = [max(len(text) for text in (p, *(cells[g][i] for g in names))) for i, p in enumerate(ranked)]
        wide = max(map(len, names + ["group"]))
        print(f"\n{next(section)}. By group (successes of tries)")
        print(f"   {'group':<{wide}}  tasks  " + "  ".join(f"{p:>{w}}" for p, w in zip(ranked, widths)))
        for g in names:
            print(f"   {g:<{wide}}  {len(members[g]):>5}  " + "  ".join(f"{c:>{w}}" for c, w in zip(cells[g], widths)))


# ---------- the command line ----------

def main():
    parser = argparse.ArgumentParser(description=__doc__.replace("python howsure.py", run_as()), formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--confidence", type=float, default=0.95, help="default 0.95")
    parser.add_argument("--version", action="version", version=f"howsure {VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, func, about):
        p = commands.add_parser(name, help=about)
        p.set_defaults(func=func)
        return p.add_argument

    def plan_options(arg):
        arg("--target", type=float, required=True, help="success rate to prove, e.g. 0.9")
        arg("--failures", type=int, default=0, help="failures you allow (default 0; allowing 1 means more tries)")
        arg("--spots", default="training", help="training (T1-T9), between (I1-I4), outside (E1-E3), all, or a list like T1,T5,E2")
        arg("--brains", default="", help="names to test, comma separated, e.g. act,smolvla (default: one robot)")
        arg("--seed", type=int, default=0, help="shuffle seed (default 0)")

    history_help = f"history file (default {HISTORY_FILE} in this folder)"
    claim_help = "also check if you can claim this success rate, e.g. 0.9"

    arg = command("range", cmd_range, "real success rate from successes and tries")
    arg("successes", type=int)
    arg("tries", type=int)

    arg = command("need", cmd_need, "tries needed to claim a success rate")
    arg("target", type=float, help="e.g. 0.95 for 95%%")
    arg("--failures", type=int, default=0, help="failures you allow (default 0)")

    arg = command("compare", cmd_compare, "does model A beat model B, or could the gap be chance?")
    for name in ("a_succ", "a_tries", "b_succ", "b_tries"):
        arg(name, type=int)

    arg = command("compare-plan", cmd_compare_plan, "how many tries each before A and B can be told apart?")
    arg("a_rate", type=float, help="your guess at A's true success rate, e.g. 0.8")
    arg("b_rate", type=float, help="your guess at B's true success rate, e.g. 0.5")
    arg("--chance", type=float, default=0.8, help="how often the test should find the gap (default 0.8)")

    arg = command("report", cmd_report, "full picture from a CSV file of tries")
    arg("file", help="CSV with columns brain, success, reason (spot is optional)")
    arg("--target", type=float, help=claim_help)

    arg = command("plan", cmd_plan, "make a shuffled test checklist to prove a success rate")
    plan_options(arg)
    arg("--out", default="plan.csv", help="checklist file to write (default plan.csv)")

    arg = command("scores", cmd_scores, "averages with ranges, when each try has a number")
    arg("file", help="CSV with columns brain, score")
    arg("--lower-is-better", action="store_true", help="for scores like time or error")
    arg("--seed", type=int, default=0, help="random seed, so results repeat exactly (default 0)")

    arg = command("lerobot", cmd_lerobot, "read lerobot-eval results directly (one run, or compare two)")
    arg("runs", nargs="+", help="folder that lerobot-eval wrote (its --output_dir), or an eval_info.json file")
    arg("--target", type=float, help=claim_help)
    arg("--all-tasks", action="store_true", help="list every task instead of the first 15")

    arg = command("lebox", cmd_lebox, "read the results.jsonl a LeBox session writes (one policy, or compare two)")
    arg("results", nargs="+", help="a LeBox output folder (holding results.jsonl), or the results.jsonl file")
    arg("--target", type=float, help="also say which tasks are settled at this success rate, e.g. 0.9")
    arg("--count-aborted", action="store_true", help="count aborted episodes as failures instead of leaving them out")
    arg("--all-tasks", action="store_true", help="list every unsettled task instead of the first 5")

    arg = command("tasks", cmd_tasks, "a test made of many different tasks: honest ranges, and which gaps between policies are clear")
    arg("file", help="CSV with one row per task and policy: task, policy, successes, tries (and optionally group or robot)")
    arg("--all-pairs", action="store_true", help="compare every pair of policies instead of neighbours in the ranking")

    arg = command("ship", cmd_ship, "one verdict: is this robot ready to ship? (YES, NOT YET or NO)")
    arg("file", help="CSV with columns brain, success, reason (like report), or a lerobot-eval folder")
    arg("--target", type=float, required=True, help="success rate it must reach, e.g. 0.9")
    arg("--brain", help="which brain to judge, if the file has more than one")
    arg("--rare", action="append", metavar="NAME[=LIMIT]",
        help="a rare failure to put an upper bound on, e.g. collision. Add a limit to make it part of "
             "the verdict: collision=0.02 means at most 2%% of tries. Can be given more than once.")
    arg("--conditions", default="", help='what was tested, printed on the page, e.g. "SO-101, red cube, desk lamp"')
    arg("--target-from", default="", metavar="WHO", help='who set the target and why, printed on the page, e.g. "customer spec v2" or "our own call"')
    arg("--out", default="ship_report.html", help="page to write (default ship_report.html; 'none' to skip)")

    arg = command("test", cmd_test, "walk through a real-robot test one try at a time, and stop when it is settled")
    plan_options(arg)
    arg("--file", default="test.csv", help="where the tries are saved (default test.csv; an existing file is carried on)")
    arg("--keep-going", action="store_true", help="run every planned try even after the answer is settled")

    arg = command("log", cmd_log, "save one version's test into the history, to check later versions against")
    arg("file", help="CSV with columns brain, success, reason (like report), a JSON-lines file with the same keys, or a lerobot-eval folder")
    arg("--name", help="what to call this version, e.g. v2 or step_40000 (default: the brain's or the file's name)")
    arg("--brain", help="which brain to log, if the file has more than one")
    arg("--match", metavar="COLUMN[,COLUMN]", help="column(s) naming the setup each try ran on, e.g. seed or dot,angle. Versions run on the same "
        "setups are then compared try by try (default: seed, episode, placement, setup, scene, case or spot if present)")
    arg("--update", action="store_true", help="this name is already logged: replace its tries with this bigger file")
    arg("--history", default=HISTORY_FILE, help=history_help)

    arg = command("check", cmd_check, "is the newest version worse, better or the same as the one before? (exit code 1 if WORSE)")
    arg("--new", metavar="NAME", help="version to check (default: the last one logged)")
    arg("--against", metavar="NAME", help="version to check it against (default: the one logged before it)")
    arg("--margin", type=float, default=0.1, help="smallest change you care about, as a share (default 0.1 = 10 points)")
    arg("--history", default=HISTORY_FILE, help=history_help)

    args = parser.parse_args()
    if not 0 < args.confidence < 1:
        hint = f" Did you mean {args.confidence / 100:g}?" if 1 < args.confidence < 100 else ""
        parser.error(f"--confidence must be between 0 and 1, e.g. 0.95 for 95%.{hint}")
    try:
        args.func(args)
    except (ValueError, OSError) as e:
        print(f"howsure: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
