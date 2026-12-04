"""
How sure are we? Honest numbers for robot test results.

What it answers:

    python howsure.py range 17 20
        "My robot succeeded 17 of 20 times. What is the real success rate?"

    python howsure.py need 0.95
        "How many tries in a row do I need to claim at least 95% success?"
    python howsure.py need 0.95 --failures 1
        "...if I allow one failure along the way?"

    python howsure.py compare 15 20 9 20
        "Model A got 15 of 20, model B got 9 of 20. Is A really better, or is it luck?"

    python howsure.py report runs.csv
        "Here is a file of test runs. Give me the whole picture."
        One row per try. Columns: brain, success (1 or 0), reason (why it failed, can be blank).

    python howsure.py plan --target 0.9 --out plan.csv
        "I want to prove my robot hits 90%. Make me a test checklist."
        Spreads the tries across your grid-sheet spots in shuffled order. Fill it in,
        then run: python howsure.py report plan.csv --target 0.9

    python howsure.py scores runs.csv
        "My tries have a number, not pass/fail (reward, distance, time). Who is really best?"
        One row per try. Columns: brain, score. Add --lower-is-better for things like time.

    python howsure.py lerobot outputs/eval/my_run
        "I ran lerobot-eval. What do the results really say?"
        Reads the eval_info.json that lerobot-eval saves. No CSV needed.
    python howsure.py lerobot outputs/eval/run_a outputs/eval/run_b
        "Is checkpoint A really better than checkpoint B?"
        If both runs used the same seeds, episodes are matched one to one (a sharper test).

Everything uses 95% confidence by default. Change it with --confidence 0.9 (or 0.99).
No extra packages needed: only Python's built-in modules.
"""

import argparse
import csv
import json
import math
import os
import random
from statistics import NormalDist


def z_for(confidence):
    """The number of standard deviations that covers `confidence` of a bell curve (1.96 for 95%)."""
    return NormalDist().inv_cdf(0.5 + confidence / 2)


def success_range(successes, tries, confidence=0.95):
    """
    Wilson score interval: the range the true success rate probably sits in.

    Why not just successes / tries? Because 17/20 = 85% sounds exact, but with only
    20 tries the true rate could easily be 70% or 93%. Wilson also behaves sensibly
    at 0 of n and n of n, where the simple formula gives a silly zero-width range.
    """
    if tries <= 0 or not 0 <= successes <= tries:
        raise ValueError("need 0 <= successes <= tries and tries > 0")
    z = z_for(confidence)
    p = successes / tries
    denom = 1 + z * z / tries
    centre = (p + z * z / (2 * tries)) / denom
    half = z * math.sqrt(p * (1 - p) / tries + z * z / (4 * tries * tries)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def binom_cdf(k, n, q):
    """Chance of seeing k or fewer events in n tries, if each happens with chance q."""
    try:
        return sum(math.comb(n, i) * q**i * (1 - q) ** (n - i) for i in range(k + 1))
    except OverflowError:  # thousands of tries: the counts get too big for plain multiplication, so add logs
        if q <= 0:
            return 1.0
        if q >= 1:
            return 1.0 if k >= n else 0.0
        log_q, log_rest = math.log(q), math.log(1 - q)
        return min(1.0, sum(
            math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * log_q + (n - i) * log_rest)
            for i in range(k + 1)
        ))


def tries_needed(target, failures=0, confidence=0.95, limit=1_000_000):
    """
    Smallest number of tries such that seeing at most `failures` failures lets you claim
    "the true success rate is at least `target`" at the given confidence.

    The logic: if the robot were really only `target` good, seeing that few failures
    should be unlikely (less than 1 - confidence). With 0 failures this is the
    "rule of three": about 3 / (1 - target) tries.
    """
    if not 0 < target < 1:
        raise ValueError("target must be between 0 and 1, e.g. 0.95")
    if failures < 0:
        raise ValueError("--failures can't be negative")
    q = 1 - target  # chance of a failure if the robot is exactly at the target
    alpha = 1 - confidence
    if failures == 0:
        return math.ceil(math.log(alpha) / math.log(target))
    n = failures + 1
    while n <= limit:
        if binom_cdf(failures, n, q) <= alpha:
            return n
        n += 1
    raise ValueError("needs more than a million tries; lower the target")


def fisher_two_sided(a_succ, a_tries, b_succ, b_tries):
    """
    Fisher's exact test: the chance of a gap at least this big if A and B were really
    equally good and the difference was luck. Small (under 0.05) means probably a real
    difference. Exact, so it works for the small numbers robot tests produce.
    """
    total_succ = a_succ + b_succ
    total = a_tries + b_tries

    def prob(x):  # chance that A gets exactly x of the successes, if luck alone decides
        return math.comb(a_tries, x) * math.comb(b_tries, total_succ - x) / math.comb(total, total_succ)

    observed = prob(a_succ)
    lo, hi = max(0, total_succ - b_tries), min(a_tries, total_succ)
    p = sum(prob(x) for x in range(lo, hi + 1) if prob(x) <= observed * (1 + 1e-9))
    return min(1.0, p)


def pct(x):
    """85% stays 85%, and 99.9999% is never rounded up to a misleading 100% (or 0.01% down to 0%)."""
    for decimals in (1, 2, 3, 4, 5, 6):
        text = f"{100 * x:.{decimals}f}".rstrip("0").rstrip(".")
        if not ((text == "100" and x < 1) or (text == "0" and x > 0)):
            break
    return text + "%"


def cmd_range(args):
    lo, hi = success_range(args.successes, args.tries, args.confidence)
    print(f"{args.successes} of {args.tries} = {pct(args.successes / args.tries)} measured")
    print(f"The real success rate is probably between {pct(lo)} and {pct(hi)} ({pct(args.confidence)} confidence)")
    width = hi - lo
    if width > 0.3:
        print("That range is wide. More tries would narrow it.")
    if args.successes == args.tries:
        print(f"No failures seen. That only proves the failure rate is probably below {pct(1 - lo)}.")


def cmd_need(args):
    n = tries_needed(args.target, args.failures, args.confidence)
    allowed = "with no failures" if args.failures == 0 else f"with at most {args.failures} failure(s)"
    print(f"To claim at least {pct(args.target)} success ({pct(args.confidence)} confidence),")
    print(f"you need {n} tries {allowed}.")
    if args.failures == 0:
        print(f"Rule of thumb check: 3 / (1 - {args.target}) = {3 / (1 - args.target):.0f}")


def cmd_compare(args):
    for name, succ, tries in (("A", args.a_succ, args.a_tries), ("B", args.b_succ, args.b_tries)):
        if tries <= 0 or not 0 <= succ <= tries:
            raise ValueError(f"{name}: need 0 <= successes <= tries and tries > 0 (got {succ} of {tries})")
    a_rate, b_rate = args.a_succ / args.a_tries, args.b_succ / args.b_tries
    p = fisher_two_sided(args.a_succ, args.a_tries, args.b_succ, args.b_tries)
    a_lo, a_hi = success_range(args.a_succ, args.a_tries, args.confidence)
    b_lo, b_hi = success_range(args.b_succ, args.b_tries, args.confidence)
    print(f"A: {args.a_succ} of {args.a_tries} = {pct(a_rate)}  (probably {pct(a_lo)} to {pct(a_hi)})")
    print(f"B: {args.b_succ} of {args.b_tries} = {pct(b_rate)}  (probably {pct(b_lo)} to {pct(b_hi)})")
    print(f"Chance a gap this big is just luck: {p:.3f}")
    if p < 1 - args.confidence:
        better = "A" if a_rate > b_rate else "B"
        print(f"Verdict: {better} is really better ({pct(args.confidence)} confidence).")
    else:
        print("Verdict: not sure yet. The gap could be luck. Run more tries before claiming a difference.")


BRAIN_COLS = ("brain", "policy", "model")
SUCCESS_COLS = ("success", "result", "outcome")
REASON_COLS = ("reason", "first_failure", "failure")
YES = {"1", "yes", "y", "true", "success", "pass", "ok"}
NO = {"0", "no", "n", "false", "failure", "fail"}


def pick_column(header, options):
    lowered = {h.strip().lower(): h for h in header}
    for name in options:
        if name in lowered:
            return lowered[name]
    return None


SPOT_COLS = ("spot", "position", "start", "location")


def read_runs(path, with_spot=False, blanks=None):
    """
    Read a CSV of tries. Returns a list of (brain, success True/False, reason),
    or (brain, success, reason, spot) when with_spot is True.
    Rows with an empty success cell are skipped (a checklist not filled in yet);
    pass a list as blanks to count them.
    """
    with open(path, newline="", encoding="utf-8-sig") as f:  # utf-8-sig copes with Excel files
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"{path} is empty")
        brain_col = pick_column(reader.fieldnames, BRAIN_COLS)
        success_col = pick_column(reader.fieldnames, SUCCESS_COLS)
        reason_col = pick_column(reader.fieldnames, REASON_COLS)
        spot_col = pick_column(reader.fieldnames, SPOT_COLS)
        if success_col is None:
            raise ValueError(f"{path} needs a column called one of: {', '.join(SUCCESS_COLS)}")
        runs = []
        for line_no, row in enumerate(reader, start=2):
            raw = (row.get(success_col) or "").strip().lower()
            if raw in YES:
                ok = True
            elif raw in NO:
                ok = False
            elif raw == "":
                if blanks is not None and any((v or "").strip() for v in row.values()):
                    blanks.append(line_no)
                continue  # skip rows not filled in yet
            else:
                raise ValueError(f"line {line_no}: '{row.get(success_col)}' is not a success value (use 1 or 0)")
            brain = (row.get(brain_col) or "").strip() if brain_col else ""
            reason = (row.get(reason_col) or "").strip() if reason_col else ""
            if with_spot:
                spot = (row.get(spot_col) or "").strip() if spot_col else ""
                runs.append((brain or "all", ok, reason, spot))
            else:
                runs.append((brain or "all", ok, reason))
    if not runs:
        raise ValueError(f"{path} has no tries in it")
    return runs


def can_claim(failures, tries, target, confidence):
    """True if seeing this few failures would be unlikely were the robot only at the target rate."""
    return binom_cdf(failures, tries, 1 - target) <= 1 - confidence


def claim_verdict(successes, tries, target, confidence):
    """One sentence answering: can this robot claim at least `target` success?"""
    fails = tries - successes
    if can_claim(fails, tries, target, confidence):
        return f"YES. {fails} failure(s) in {tries} tries is enough to back up {pct(target)}."
    no = f"NO. {fails} failure(s) in {tries} tries: this robot is probably below {pct(target)}."
    if successes / tries < target:
        return no
    # Smallest number of extra clean tries that would be enough. More clean tries only ever help,
    # so double until it works, then narrow down.
    high = 1
    while not can_claim(fails, tries + high, target, confidence):
        high *= 2
        if high > 100_000:
            return no
    low = high // 2  # known not to be enough (or 0, already ruled out above)
    while high - low > 1:
        mid = (low + high) // 2
        if can_claim(fails, tries + mid, target, confidence):
            high = mid
        else:
            low = mid
    return f"NOT YET. {fails} failure(s) in {tries} tries. {high} more tries with no failures would do it."


def cmd_report(args):
    if args.target is not None and not 0 < args.target < 1:
        raise ValueError("--target must be between 0 and 1, e.g. 0.9")
    blanks = []
    rows = read_runs(args.file, with_spot=True, blanks=blanks)
    runs = [(b, ok, r) for b, ok, r, _ in rows]
    conf = args.confidence

    totals = {}
    for brain, ok, _ in runs:
        s, n = totals.get(brain, (0, 0))
        totals[brain] = (s + ok, n + 1)
    ranked = sorted(totals.items(), key=lambda kv: kv[1][0] / kv[1][1], reverse=True)

    print(f"REPORT: {args.file}  ({len(runs)} tries, {pct(conf)} confidence)")
    print()
    print("1. Success rate per brain")
    width = max(len(b) for b in totals)
    for brain, (s, n) in ranked:
        lo, hi = success_range(s, n, conf)
        flag = "  <- under 20 tries, treat with care" if n < 20 else ""
        print(f"   {brain:<{width}}  {s:>4} of {n:<4} = {pct(s / n):>6}   probably {pct(lo)} to {pct(hi)}{flag}")

    section = 2
    if len(ranked) >= 2:
        (a, (a_s, a_n)), (b, (b_s, b_n)) = ranked[0], ranked[1]
        p = fisher_two_sided(a_s, a_n, b_s, b_n)
        print()
        print(f"{section}. Is the top brain really the best?  {a} vs {b}")
        section += 1
        print(f"   Chance the gap is just luck: {p:.3f}")
        if p < 1 - conf:
            print(f"   Verdict: {a} is really better than {b}.")
        else:
            print(f"   Verdict: not sure yet. {a} and {b} could be equally good. Run more tries.")

    failures = [reason or "(no reason given)" for _, ok, reason in runs if not ok]
    print()
    print(f"{section}. Why it failed  ({len(failures)} failed tries)")
    section += 1
    if not failures:
        print("   No failures in this file.")
    else:
        counts = {}
        for r in failures:
            counts[r] = counts.get(r, 0) + 1
        for reason, k in sorted(counts.items(), key=lambda kv: kv[1], reverse=True):
            lo, hi = success_range(k, len(failures), conf)
            print(f"   {reason:<20} {k:>4}  = {pct(k / len(failures)):>6} of failures   probably {pct(lo)} to {pct(hi)}")

    spots = {}
    for _, ok, _, spot in rows:
        if spot:
            s_, n_ = spots.get(spot, (0, 0))
            spots[spot] = (s_ + ok, n_ + 1)
    if len(spots) >= 2:
        print()
        print(f"{section}. Success by spot (does it only fail in certain places?)")
        sw = max(len(k) for k in spots)
        for spot, (s_, n_) in sorted(spots.items(), key=lambda kv: (kv[0][:1], int(kv[0][1:]) if kv[0][1:].isdigit() else 0, kv[0])):
            lo, hi = success_range(s_, n_, conf)
            print(f"   {spot:<{sw}}  {s_:>3} of {n_:<3} = {pct(s_ / n_):>6}   probably {pct(lo)} to {pct(hi)}")
        if min(n_ for _, n_ in spots.values()) < 10:
            print("   (Few tries per spot, so these ranges are wide: use them to find problem spots, not to prove anything.)")
        section += 1

    if args.target is not None:
        t = args.target
        print()
        print(f"{section}. Can you claim at least {pct(t)} success? ({pct(conf)} confidence)")
        for brain, (s_, n_) in ranked:
            print(f"   {brain:<{width}}  {claim_verdict(s_, n_, t, conf)}")

    print()
    s_all = sum(ok for _, ok, _ in runs)
    lo, hi = success_range(s_all, len(runs), conf)
    print(f"Overall: {s_all} of {len(runs)} = {pct(s_all / len(runs))}, probably {pct(lo)} to {pct(hi)}")
    if blanks:
        print(f"Note: {len(blanks)} planned tries are not filled in yet (left out above).")


SCORE_COLS = ("score", "reward", "return", "value", "distance", "time")


def read_scores(path):
    """Read a CSV of tries with a number each. Returns {brain: [scores]}."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"{path} is empty")
        brain_col = pick_column(reader.fieldnames, BRAIN_COLS)
        score_col = pick_column(reader.fieldnames, SCORE_COLS)
        if score_col is None:
            raise ValueError(f"{path} needs a column called one of: {', '.join(SCORE_COLS)}")
        groups = {}
        for line_no, row in enumerate(reader, start=2):
            raw = (row.get(score_col) or "").strip()
            if raw == "":
                continue  # skip blank rows
            try:
                value = float(raw)
            except ValueError:
                raise ValueError(f"line {line_no}: '{raw}' is not a number") from None
            if not math.isfinite(value):
                raise ValueError(f"line {line_no}: '{raw}' is not a usable number")
            brain = ((row.get(brain_col) or "").strip() if brain_col else "") or "all"
            groups.setdefault(brain, []).append(value)
    if not groups:
        raise ValueError(f"{path} has no tries in it")
    return groups


def mean(xs):
    return sum(xs) / len(xs)


def percentile(sorted_xs, q):
    """Value below which a fraction q of the sorted list falls (linear interpolation)."""
    pos = q * (len(sorted_xs) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def average_range(xs, confidence=0.95, rng=None, resamples=10_000):
    """
    Bootstrap range for the true average: re-draw the tries with replacement many times
    and see how much the average moves. Works for any shape of scores, no bell curve needed.
    With very few tries (under about 10) the range comes out too narrow, so treat it with care.
    """
    if len(xs) < 2:
        raise ValueError("need at least 2 tries to give a range")
    rng = rng or random.Random(0)
    n = len(xs)
    means = sorted(mean([xs[rng.randrange(n)] for _ in range(n)]) for _ in range(resamples))
    alpha = 1 - confidence
    return percentile(means, alpha / 2), percentile(means, 1 - alpha / 2)


def difference_range(a, b, confidence=0.95, rng=None, resamples=10_000):
    """Bootstrap range for (average of a) minus (average of b)."""
    rng = rng or random.Random(0)
    na, nb = len(a), len(b)
    diffs = sorted(
        mean([a[rng.randrange(na)] for _ in range(na)]) - mean([b[rng.randrange(nb)] for _ in range(nb)])
        for _ in range(resamples)
    )
    alpha = 1 - confidence
    return percentile(diffs, alpha / 2), percentile(diffs, 1 - alpha / 2)


def permutation_p(a, b, rng=None, resamples=10_000, exact_limit=100_000):
    """
    Chance of a gap in averages at least this big if A and B were really equally good.
    Shuffles which tries belong to A and which to B, many times. When the number of
    possible shuffles is small enough, it checks every one of them (exact).
    """
    pooled = a + b
    na, total = len(a), sum(pooled)
    observed = abs(mean(a) - mean(b))
    tol = 1e-9 * max(1.0, observed)

    def gap(a_sum):
        return abs(a_sum / na - (total - a_sum) / len(b))

    if math.comb(len(pooled), na) <= exact_limit:
        from itertools import combinations
        hits = count = 0
        for idx in combinations(range(len(pooled)), na):
            count += 1
            hits += gap(sum(pooled[i] for i in idx)) >= observed - tol
        return hits / count
    rng = rng or random.Random(0)
    hits = 0
    for _ in range(resamples):
        hits += gap(sum(rng.sample(pooled, na))) >= observed - tol
    return (hits + 1) / (resamples + 1)


def num(x):
    """Readable number: 12.35, 0.0123, 1,250."""
    if abs(x) >= 1000:
        return f"{x:,.0f}"
    if abs(x) >= 1 or x == 0:
        return f"{x:.2f}".rstrip("0").rstrip(".")
    return f"{x:.3g}"


def cmd_scores(args):
    groups = read_scores(args.file)
    conf = args.confidence
    rng = random.Random(args.seed)
    sign = -1 if args.lower_is_better else 1
    ranked = sorted(groups.items(), key=lambda kv: sign * mean(kv[1]), reverse=True)
    total = sum(len(v) for v in groups.values())
    better = "lower" if args.lower_is_better else "higher"

    print(f"SCORES: {args.file}  ({total} tries, {pct(conf)} confidence, {better} is better)")
    print()
    print("1. Average score per brain")
    width = max(len(b) for b in groups)
    for brain, xs in ranked:
        if len(xs) < 2:
            print(f"   {brain:<{width}}  {len(xs):>4} try    average {num(mean(xs)):>8}   (need 2+ tries for a range)")
            continue
        lo, hi = average_range(xs, conf, rng)
        flag = "  <- under 10 tries, range is likely too narrow" if len(xs) < 10 else ""
        print(f"   {brain:<{width}}  {len(xs):>4} tries  average {num(mean(xs)):>8}   probably {num(lo)} to {num(hi)}{flag}")

    if len(ranked) >= 2 and len(ranked[0][1]) >= 2 and len(ranked[1][1]) >= 2:
        (a, xa), (b, xb) = ranked[0], ranked[1]
        lo, hi = difference_range(xa, xb, conf, rng)
        p = permutation_p(xa, xb, rng)
        print()
        print(f"2. Is the top brain really the best?  {a} vs {b}")
        print(f"   Gap in averages: {num(mean(xa) - mean(xb))}  (probably {num(lo)} to {num(hi)})")
        print(f"   Chance the gap is just luck: {p:.3f}")
        if p < 1 - conf:
            print(f"   Verdict: {a} is really better than {b}.")
        else:
            print(f"   Verdict: not sure yet. {a} and {b} could be equally good. Run more tries.")


SPOT_GROUPS = {
    "training": [f"T{i}" for i in range(1, 10)],
    "between": [f"I{i}" for i in range(1, 5)],
    "outside": [f"E{i}" for i in range(1, 4)],
}
SPOT_GROUPS["all"] = SPOT_GROUPS["training"] + SPOT_GROUPS["between"] + SPOT_GROUPS["outside"]


def parse_list(text):
    return [x.strip() for x in text.split(",") if x.strip()]


def make_plan(target, failures, confidence, spots, brains, seed):
    """Returns (rows, tries_per_brain, per_spot, failures_allowed)."""
    needed = tries_needed(target, failures, confidence)
    per_spot = math.ceil(needed / len(spots))
    total = per_spot * len(spots)
    allowed = failures
    while can_claim(allowed + 1, total, target, confidence):
        allowed += 1  # rounding up to fill every spot evenly can buy an extra allowed failure
    trials = [(brain, spot) for brain in brains for spot in spots for _ in range(per_spot)]
    random.Random(seed).shuffle(trials)
    rows = [{"run": i, "brain": b, "spot": sp, "success": "", "reason": "", "notes": ""} for i, (b, sp) in enumerate(trials, 1)]
    return rows, total, per_spot, allowed


def cmd_plan(args):
    if not 0 < args.target < 1:
        raise ValueError("--target must be between 0 and 1, e.g. 0.9")
    spots = SPOT_GROUPS.get(args.spots.lower()) or parse_list(args.spots)
    if not spots:
        raise ValueError("--spots needs a group (training, between, outside, all) or a list like T1,T2,T3")
    if len(set(spots)) != len(spots):
        raise ValueError("--spots lists the same spot twice")
    brains = parse_list(args.brains) or ["robot"]
    rows, total, per_spot, allowed = make_plan(args.target, args.failures, args.confidence, spots, brains, args.seed)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["run", "brain", "spot", "success", "reason", "notes"])
        w.writeheader()
        w.writerows(rows)

    print(f"PLAN: prove at least {pct(args.target)} success ({pct(args.confidence)} confidence)")
    print()
    print(f"Tries per brain: {total}  ({per_spot} at each of {len(spots)} spots: {', '.join(spots)})")
    if len(brains) > 1:
        print(f"Brains: {', '.join(brains)}  ({total * len(brains)} tries in all, mixed together)")
    print(f"Pass rule: at most {allowed} failure(s) in {total} tries means you can claim at least {pct(args.target)}.")
    print(f"Order is shuffled so easy and hard spots don't bunch up (seed {args.seed}, same seed gives the same order).")
    print()
    print(f"Wrote {args.out}. For each run, put the robot's object on that spot, run it, then fill in:")
    print("   success: 1 if it worked, 0 if not")
    print("   reason:  if it failed, the first thing that went wrong (missed_grasp, dropped, ...)")
    print()
    print(f"Then: python howsure.py report {args.out} --target {args.target}")


def find_eval_info(path):
    """Accepts an eval_info.json file, or a folder with one inside it (lerobot-eval's --output_dir)."""
    if os.path.isfile(path):
        return path
    if not os.path.isdir(path):
        raise ValueError(f"{path} does not exist")
    direct = os.path.join(path, "eval_info.json")
    if os.path.isfile(direct):
        return direct
    found = sorted(os.path.join(root, "eval_info.json") for root, _, files in os.walk(path) if "eval_info.json" in files)
    if len(found) == 1:
        return found[0]
    if not found:
        raise ValueError(f"no eval_info.json in {path}. Point at the folder lerobot-eval wrote (its --output_dir).")
    shown = "\n  ".join(os.path.dirname(f) for f in found[:10])
    raise ValueError(f"{path} holds {len(found)} eval runs. Name the one(s) you want:\n  {shown}")


def read_lerobot(path):
    """
    Read one lerobot-eval result. Returns (episodes, task_text) where episodes is a list of
    (task, success True/False, reward or None, seed or None) and task_text maps a task to its
    instruction when lerobot saved one.

    Copes with the three layouts lerobot-eval has written over time:
      per_task -> metrics -> per_episode   (newest: one entry per episode, with its seed)
      per_task -> metrics -> successes     (lists per task, no seeds)
      per_episode at the top               (older single-task runs)
    """
    file = find_eval_info(path)
    with open(file, encoding="utf-8") as f:
        try:
            info = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f"{file} is not valid JSON ({e})") from None
    if not isinstance(info, dict):
        raise ValueError(f"{file} does not look like a lerobot-eval result")

    def reward_of(value):
        return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None

    episodes = []
    if isinstance(info.get("per_task"), list):
        for entry in info["per_task"]:
            task = f"{entry.get('task_group', 'task')}_{entry.get('task_id', 0)}"
            metrics = entry.get("metrics") or {}
            if metrics.get("per_episode"):
                for ep in metrics["per_episode"]:
                    episodes.append((task, bool(ep["success"]), reward_of(ep.get("sum_reward")), ep.get("seed")))
            else:
                rewards = metrics.get("sum_rewards") or []
                for i, ok in enumerate(metrics.get("successes") or []):
                    episodes.append((task, bool(ok), reward_of(rewards[i]) if i < len(rewards) else None, None))
    elif isinstance(info.get("per_episode"), list):
        for ep in info["per_episode"]:
            episodes.append(("all", bool(ep["success"]), reward_of(ep.get("sum_reward")), ep.get("seed")))
    else:
        raise ValueError(f"{file} does not look like a lerobot-eval result (no per_task or per_episode in it)")
    if not episodes:
        raise ValueError(f"{file} has no episodes in it")

    task_text = {}
    described = os.path.join(os.path.dirname(file), "task_descriptions.json")
    if os.path.isfile(described):
        try:
            with open(described, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                task_text = {k: str(v) for k, v in loaded.items()}
        except (json.JSONDecodeError, OSError):
            pass  # the descriptions are a nice extra, never a reason to fail
    return episodes, task_text


def matched_luck(only_a, only_b):
    """
    Exact McNemar test for matched tries. When A and B ran the very same episodes, only the
    episodes where they disagree carry information. If the two were equally good, each
    disagreement would be a coin flip, so this is the chance of a split at least this lopsided.
    """
    n = only_a + only_b
    if n == 0:
        return 1.0
    # whole-number arithmetic, so it stays exact however many episodes there are
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n)


def match_by_seed(a, b):
    """
    If runs a and b used exactly the same (task, seed) episodes, return the matched pairs as a
    list of (a_success, b_success). Otherwise return (None, how many episodes do line up).
    """
    def keyed(episodes):
        out = {}
        for task, ok, _, seed in episodes:
            if not isinstance(seed, (int, str)) or isinstance(seed, bool) or (task, seed) in out:
                return None  # no seed saved, or a seed used twice: can't match one to one
            out[(task, seed)] = ok
        return out

    ka, kb = keyed(a), keyed(b)
    if ka is None or kb is None:
        return None, 0
    shared = ka.keys() & kb.keys()
    if len(shared) == len(ka) == len(kb):
        return [(ka[k], kb[k]) for k in sorted(shared, key=str)], len(shared)
    return None, len(shared)


def luck(p):
    """0.064 stays 0.064, but a tiny chance is never shown as a misleading 0.000."""
    return "under 0.001" if p < 0.0005 else f"{p:.3f}"


def short_names(paths):
    """Label each run by its folder name, unless two runs would get the same label."""
    names = []
    for p in paths:
        folder = os.path.dirname(find_eval_info(p)) or "."
        names.append(os.path.basename(os.path.abspath(folder)))
    return names if len(set(names)) == len(names) else list(paths)


def task_order(task):
    head, _, tail = task.rpartition("_")
    return (head, int(tail)) if tail.isdigit() else (task, 0)


def cmd_lerobot(args):
    conf = args.confidence
    if len(set(args.runs)) != len(args.runs):
        raise ValueError("the same run is listed twice")
    names = short_names(args.runs)
    runs, task_text = {}, {}
    for name, path in zip(names, args.runs):
        runs[name], text = read_lerobot(path)
        task_text.update(text)
    width = max(len(n) for n in names)

    def count(episodes):
        return sum(ok for _, ok, _, _ in episodes), len(episodes)

    def per_task(episodes):
        out = {}
        for task, ok, _, _ in episodes:
            s, n = out.get(task, (0, 0))
            out[task] = (s + ok, n + 1)
        return out

    def describe(task):
        text = task_text.get(task, "")
        return f"   {text[:57].rstrip() + '...' if len(text) > 60 else text}" if text else ""

    ranked = sorted(runs.items(), key=lambda kv: count(kv[1])[0] / count(kv[1])[1], reverse=True)
    total = sum(len(e) for e in runs.values())
    what = f"{len(runs)} runs, {total} episodes" if len(runs) > 1 else f"{total} episodes"
    title = args.runs[0] if len(runs) == 1 else " vs ".join(n for n, _ in ranked)
    print(f"LEROBOT EVAL: {title}  ({what}, {pct(conf)} confidence)")
    print()

    print("1. Overall success" + (" per run" if len(runs) > 1 else ""))
    for name, episodes in ranked:
        s, n = count(episodes)
        lo, hi = success_range(s, n, conf)
        flag = "  <- under 20 episodes, treat with care" if n < 20 else ""
        if len(runs) > 1:
            print(f"   {name:<{width}}  {s:>4} of {n:<4} = {pct(s / n):>6}   probably {pct(lo)} to {pct(hi)}{flag}")
        else:
            print(f"   {s} of {n} = {pct(s / n)}   probably {pct(lo)} to {pct(hi)}{flag}")
    section = 2

    if len(ranked) >= 2:
        (a, ea), (b, eb) = ranked[0], ranked[1]
        (a_s, a_n), (b_s, b_n) = count(ea), count(eb)
        unmatched_p = fisher_two_sided(a_s, a_n, b_s, b_n)
        pairs, lined_up = match_by_seed(ea, eb)
        print()
        print(f"{section}. Is the top run really the best?  {a} vs {b}")
        section += 1
        if pairs is not None:
            both = sum(x and y for x, y in pairs)
            neither = sum(not x and not y for x, y in pairs)
            only_a = sum(x and not y for x, y in pairs)
            only_b = sum(y and not x for x, y in pairs)
            p = matched_luck(only_a, only_b)
            print(f"   Both runs used the same {len(pairs)} seeds, so each episode is compared with its twin.")
            print(f"   Both succeeded: {both}    Both failed: {neither}")
            print(f"   Only {a} succeeded: {only_a}    Only {b} succeeded: {only_b}")
            print(f"   Chance the gap is just luck: {luck(p)}  (matched episodes)")
            print(f"   Ignoring the matching it would be {luck(unmatched_p)}.")
        else:
            p = unmatched_p
            print(f"   Chance the gap is just luck: {luck(p)}")
            if lined_up:
                print(f"   (Only {lined_up} episodes share a task and seed, so they can't be matched one to one.)")
            else:
                print("   (The runs don't share seeds, so episodes can't be matched one to one.")
                print("    Tip: run lerobot-eval with the same --seed for both and the test gets sharper.)")
        if a_s / a_n == b_s / b_n:
            print(f"   Verdict: no gap at all. {a} and {b} scored the same.")
        elif p < 1 - conf:
            print(f"   Verdict: {a} is really better than {b}.")
        else:
            print(f"   Verdict: not sure yet. {a} and {b} could be equally good. Run more episodes.")

    tasks_per_run = {name: per_task(e) for name, e in runs.items()}
    if len(ranked) == 1:
        tasks = tasks_per_run[ranked[0][0]]
        if len(tasks) >= 2:
            rows = sorted(tasks.items(), key=lambda kv: (kv[1][0] / kv[1][1], task_order(kv[0])))
            shown = rows if args.all_tasks else rows[:15]
            print()
            print(f"{section}. Success per task  ({len(tasks)} tasks, lowest first)")
            section += 1
            tw = max(len(t) for t, _ in shown)
            for task, (s, n) in shown:
                lo, hi = success_range(s, n, conf)
                print(f"   {task:<{tw}}  {s:>3} of {n:<3} = {pct(s / n):>6}   probably {pct(lo)} to {pct(hi)}{describe(task)}")
            if len(shown) < len(rows):
                print(f"   ... and {len(rows) - len(shown)} more tasks doing better. Add --all-tasks to see them.")
            if min(n for _, n in tasks.values()) < 20:
                print("   (Few episodes per task, so these ranges are wide: use them to find weak tasks, not to prove anything.)")
    else:
        a, b = ranked[0][0], ranked[1][0]
        ta, tb = tasks_per_run[a], tasks_per_run[b]
        shared = [t for t in ta if t in tb]
        if len(shared) >= 2:
            def gap(task):
                return ta[task][0] / ta[task][1] - tb[task][0] / tb[task][1]

            rows = sorted(shared, key=lambda t: (-abs(gap(t)), task_order(t)))
            shown = rows if args.all_tasks else rows[:15]
            print()
            print(f"{section}. Where they differ  ({len(shared)} tasks, biggest gaps first)")
            section += 1
            tw = max(len(t) for t in shown + ["task"])
            cw = max(len(a), len(b), 9)
            print(f"   {'task':<{tw}}  {a:<{cw}}  {b:<{cw}}  gap")
            for task in shown:
                ca = f"{ta[task][0]} of {ta[task][1]}"
                cb = f"{tb[task][0]} of {tb[task][1]}"
                points = round(100 * gap(task))
                print(f"   {task:<{tw}}  {ca:<{cw}}  {cb:<{cw}}  {points:+d} points{describe(task)}")
            if len(shown) < len(rows):
                print(f"   ... and {len(rows) - len(shown)} more tasks with smaller gaps. Add --all-tasks to see them.")
            print("   (Per-task counts are small, so a single gap here can easily be luck: use them to see where to look.)")
            if len(shared) < max(len(ta), len(tb)):
                print(f"   (The runs don't cover the same tasks: only the {len(shared)} they share are listed.)")

    if args.target is not None:
        t = args.target
        if not 0 < t < 1:
            raise ValueError("--target must be between 0 and 1, e.g. 0.9")
        print()
        print(f"{section}. Can you claim at least {pct(t)} success? ({pct(conf)} confidence)")
        for name, episodes in ranked:
            s, n = count(episodes)
            label = f"{name:<{width}}  " if len(runs) > 1 else ""
            print(f"   {label}{claim_verdict(s, n, t, conf)}")

    if len(runs) == 1:
        print()
        print("To check one checkpoint against another: python howsure.py lerobot run_a run_b")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--confidence", type=float, default=0.95, help="default 0.95")
    sub = parser.add_subparsers(dest="command", required=True)

    r = sub.add_parser("range", help="real success rate from successes and tries")
    r.add_argument("successes", type=int)
    r.add_argument("tries", type=int)
    r.set_defaults(func=cmd_range)

    n = sub.add_parser("need", help="tries needed to claim a success rate")
    n.add_argument("target", type=float, help="e.g. 0.95 for 95%%")
    n.add_argument("--failures", type=int, default=0, help="failures you allow (default 0)")
    n.set_defaults(func=cmd_need)

    c = sub.add_parser("compare", help="is model A really better than model B?")
    c.add_argument("a_succ", type=int)
    c.add_argument("a_tries", type=int)
    c.add_argument("b_succ", type=int)
    c.add_argument("b_tries", type=int)
    c.set_defaults(func=cmd_compare)

    rp = sub.add_parser("report", help="full picture from a CSV file of tries")
    rp.add_argument("file", help="CSV with columns brain, success, reason (spot is optional)")
    rp.add_argument("--target", type=float, help="also check if you can claim this success rate, e.g. 0.9")
    rp.set_defaults(func=cmd_report)

    pl = sub.add_parser("plan", help="make a shuffled test checklist to prove a success rate")
    pl.add_argument("--target", type=float, required=True, help="success rate to prove, e.g. 0.9")
    pl.add_argument("--failures", type=int, default=0, help="failures you allow (default 0; allowing 1 means more tries)")
    pl.add_argument("--spots", default="training", help="training (T1-T9), between (I1-I4), outside (E1-E3), all, or a list like T1,T5,E2")
    pl.add_argument("--brains", default="", help="names to test, comma separated, e.g. act,smolvla (default: one robot)")
    pl.add_argument("--seed", type=int, default=0, help="shuffle seed (default 0)")
    pl.add_argument("--out", default="plan.csv", help="checklist file to write (default plan.csv)")
    pl.set_defaults(func=cmd_plan)

    sc = sub.add_parser("scores", help="averages with ranges, when each try has a number")
    sc.add_argument("file", help="CSV with columns brain, score")
    sc.add_argument("--lower-is-better", action="store_true", help="for scores like time or error")
    sc.add_argument("--seed", type=int, default=0, help="random seed, so results repeat exactly (default 0)")
    sc.set_defaults(func=cmd_scores)

    lr = sub.add_parser("lerobot", help="read lerobot-eval results directly (one run, or compare two)")
    lr.add_argument("runs", nargs="+", help="folder that lerobot-eval wrote (its --output_dir), or an eval_info.json file")
    lr.add_argument("--target", type=float, help="also check if you can claim this success rate, e.g. 0.9")
    lr.add_argument("--all-tasks", action="store_true", help="list every task instead of the first 15")
    lr.set_defaults(func=cmd_lerobot)

    args = parser.parse_args()
    if not 0 < args.confidence < 1:
        hint = f" Did you mean {args.confidence / 100:g}?" if 1 < args.confidence < 100 else ""
        parser.error(f"--confidence must be between 0 and 1, e.g. 0.95 for 95%.{hint}")
    try:
        args.func(args)
    except (ValueError, OSError) as e:
        parser.error(str(e))  # prints a short message instead of a long traceback


if __name__ == "__main__":
    main()
