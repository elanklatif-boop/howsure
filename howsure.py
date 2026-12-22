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

    python howsure.py compare-plan 0.8 0.5
        "If A is really about 80% and B about 50%, how many tries each before the test can tell?"
        Do this BEFORE comparing two brains. 20 tries each usually misses even a big gap.

    python howsure.py report runs.csv
        "Here is a file of test runs. Give me the whole picture."
        One row per try. Columns: brain, success (1 or 0), reason (why it failed, can be blank).
        More than one thing went wrong? Put ; between them: missed_grasp; dropped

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

    python howsure.py lebox runs/1
        "My LeBox test bench ran a policy. What do the results really say?"
        Reads the results.jsonl that LeBox saves. Success with ranges, why episodes failed,
        how far multi-step tasks got, whether the robot changed during the session.
    python howsure.py lebox runs/policy_a runs/policy_b --target 0.9
        "Is policy A really better, and which tasks can I stop running?"
        Episodes from the same planned start are matched one to one.

    python howsure.py ship runs.csv --target 0.9
        "Is this robot ready to ship?" One clear verdict: YES, NOT YET or NO.
        Also writes a one-page report (ship_report.html) you can print or hand to someone.
        Works on the same CSV as report, or on a lerobot-eval folder.
        Add --target-from "customer spec" so the report says who set the target.

    python howsure.py test --target 0.9
        "Walk me through the test on my real robot."
        Tells you where to put the object for each try, asks if it worked, saves as you go,
        and tells you when the answer is settled so you can stop early.

    python howsure.py log eval_v2.csv --name v2
    python howsure.py check
        "I retrained. Is the new version worse than the last one, better, or the same?"
        `log` saves each version's test into howsure_history.json. `check` compares the newest
        with the one before: WORSE, BETTER, NO REAL CHANGE or CAN'T TELL YET (and how many tries
        would tell). Tries on the same seed or placement are compared one to one.
        `check` exits with code 1 on WORSE, so a training script can stop on a regression.

Everything uses 95% confidence by default. Change it with --confidence 0.9 (or 0.99).
No extra packages needed: only Python's built-in modules.
"""

import argparse
import csv
import datetime
import hashlib
import html
import json
import math
import os
import random
import shlex
import sys
from decimal import ROUND_HALF_UP, Decimal
from statistics import NormalDist

VERSION = "0.9.3"


def run_as():
    """
    What this person types to start howsure, for the hints it prints:
    "howsure" after `pip install howsure`, "python -m howsure" when started as a module,
    "python howsure.py" when run from the file.
    """
    name = os.path.basename(sys.argv[0] or "").lower()
    if name in ("howsure", "howsure.exe"):
        return "howsure"
    main_module = sys.modules.get("__main__")
    if getattr(main_module, "__spec__", None) is not None and main_module.__spec__.name == "howsure":
        return "python -m howsure"  # started as `python -m howsure`
    return "python howsure.py"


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
    if k >= n:
        return 1.0
    if n <= 1000:  # small enough to multiply out directly
        return sum(math.comb(n, i) * q**i * (1 - q) ** (n - i) for i in range(k + 1))
    # Thousands of tries: the counts get too big to multiply, so add up logs instead.
    if q <= 0:
        return 1.0
    if q >= 1:
        return 0.0
    if k > n / 2:  # fewer terms to add from the other end
        return max(0.0, 1 - binom_cdf(n - k - 1, n, 1 - q))
    return lower_tail(k, n, q)


def lower_tail(k, n, q):
    """
    Chance of k or fewer events in n tries (0 < q < 1), by adding up the terms themselves.
    Slower than binom_cdf when k is large, but a tiny answer stays tiny: "1 minus the other side"
    can't show anything smaller than about 1e-16.
    """
    step = math.log(q) - math.log(1 - q)
    log_term = n * math.log(1 - q)  # the i = 0 term
    logs = [log_term]
    for i in range(k):
        log_term += math.log((n - i) / (i + 1)) + step
        logs.append(log_term)
    top = max(logs)
    return min(1.0, math.exp(top) * math.fsum(math.exp(v - top) for v in logs))


def tries_needed(target, failures=0, confidence=0.95, limit=1_000_000, start=0):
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
    n = max(failures + 1, start)  # `start` skips sizes already known to be too small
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


def fixed_up(value, decimals):
    """
    value with this many decimals, a half rounded up the way people do it by hand: 56.25 -> '56.3'.
    Plain formatting gives '56.2' there, and '51.2' for 51.25, which a computer stores as a hair less.
    The tiny nudge covers that hair.
    """
    return str(Decimal(value + 1e-9).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP))


def pct(x):
    """85% stays 85%, and 99.9999% is never rounded up to a misleading 100% (or 0.01% down to 0%)."""
    for decimals in (1, 2, 3, 4, 5, 6):
        text = fixed_up(100 * x, decimals).rstrip("0").rstrip(".")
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


def gap_range(a_succ, a_tries, b_succ, b_tries, confidence=0.95):
    """
    How big is the gap, A minus B? Returns (gap, low, high), each a share (0.2 = 20 points).
    The range is Newcombe's: it is built from the two Wilson ranges, so it behaves well with few tries.
    """
    a, b = a_succ / a_tries, b_succ / b_tries
    a_lo, a_hi = success_range(a_succ, a_tries, confidence)
    b_lo, b_hi = success_range(b_succ, b_tries, confidence)
    gap = a - b
    return gap, gap - math.sqrt((a - a_lo) ** 2 + (b_hi - b) ** 2), gap + math.sqrt((a_hi - a) ** 2 + (b - b_lo) ** 2)


def points(x):
    """A gap in percentage points with its sign: 0.2 -> '+20', -0.031 -> '-3.1'."""
    text = pct(abs(x))[:-1]
    return "0" if text == "0" else ("-" if x < 0 else "+") + text


def gap_size_line(gap, low, high):
    return f"Gap: A minus B = {points(gap)} points  (probably {points(low)} to {points(high)})"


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
    print(gap_size_line(*gap_range(args.a_succ, args.a_tries, args.b_succ, args.b_tries, args.confidence)))
    print(gap_line(p, 1 - args.confidence, "A and B were equally good"))
    if p < 1 - args.confidence:
        better = "A" if a_rate > b_rate else "B"
        print(f"Verdict: {better} is better. Equally good brains would show a gap this big less than {pct(1 - args.confidence)} of the time.")
    else:
        print("Verdict: not sure yet. The gap could be luck. Run more tries before claiming a difference.")


# ---------- planning a comparison: how many tries each before A and B can be told apart ----------

def fisher_cutoffs(n, alpha):
    """
    For two brains with n tries each: cut[t] is the fewest successes the better one needs, out of
    t successes between them, for Fisher's exact test to call the gap real. n + 1 means it never can.
    With equal tries the test is symmetric, so its p-value is twice the tail from that score upward.
    Only + * / on ordinary numbers are used, so the browser copy gets exactly the same answers.
    """
    cut = [n + 1] * (2 * n + 1)
    for t in range(2 * n + 1):
        top = min(n, t)
        first = t // 2 + 1  # the lowest score that is more than half of t
        if first > top:
            continue
        # weights of each split (x for one brain, t - x for the other), relative to the most even split
        weights, w = [], 1.0
        if t % 2 == 0:  # the even split x = t / 2 has weight 1; step up from it
            x = t // 2
            w = w * (n - x) * (t - x) / ((x + 1) * (n - t + x + 1))
        weights.append(w)  # the weight at `first`
        for x in range(first, top):
            w = w * (n - x) * (t - x) / ((x + 1) * (n - t + x + 1))
            weights.append(w)
        total = 0.0
        for w in reversed(weights):
            total += w
        total = 2 * total + (1.0 if t % 2 == 0 else 0.0)
        tail = 0.0
        for i in range(len(weights) - 1, -1, -1):  # add from the far end, so cut[t] ends as the lowest score that passes
            tail += weights[i]
            if 2 * tail / total < alpha:
                cut[t] = first + i
            else:
                break
    return cut


def binomial_weights(n, p):
    """The chance of each count 0..n out of n tries at rate p, built up from the likeliest count (no huge or tiny powers)."""
    mode = min(n, int((n + 1) * p))
    w = [0.0] * (n + 1)
    w[mode] = 1.0
    odds = p / (1 - p)
    for k in range(mode, n):
        w[k + 1] = w[k] * (n - k) / (k + 1) * odds
    for k in range(mode, 0, -1):
        w[k - 1] = w[k] * k / (n - k + 1) / odds
    total = 0.0
    for v in w:
        total += v
    return [v / total for v in w]


def chance_to_tell(n, better, worse, confidence=0.95):
    """With n tries each, how often Fisher's exact test calls the better brain better, if these are the true rates."""
    cut = fisher_cutoffs(n, 1 - confidence)
    a_chance, b_chance = binomial_weights(n, better), binomial_weights(n, worse)
    found = 0.0
    for a in range(1, n + 1):
        row = 0.0
        for b in range(a):
            if a >= cut[a + b]:
                row += b_chance[b]
        found += a_chance[a] * row
    return found


EXACT_COMPARE_LIMIT = 400  # above this many tries each the exact count gets slow, and the textbook formula is close enough


def round_estimate(n):
    """An estimate keeps three figures: 1,601 -> 1,600. More would look exact."""
    step = 10 ** max(0, len(str(n)) - 3)
    return (n + step // 2) // step * step


def tries_to_compare(rate_a, rate_b, confidence=0.95, chance=0.8):
    """
    The fewest tries each so that, if the true rates are rate_a and rate_b, the comparison finds
    the gap `chance` of the time. Returns (tries each, exact?, the chance at that many tries).
    """
    for rate in (rate_a, rate_b):
        if not 0 < rate < 1:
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
    if guess > EXACT_COMPARE_LIMIT:
        return round_estimate(math.ceil(guess)), False, chance
    seen = {}

    def power(n):
        if n not in seen:
            seen[n] = chance_to_tell(n, better, worse, confidence) if n >= 2 else 0.0
        return seen[n]

    high = max(2, math.ceil(guess))
    while power(high) < chance:
        high = math.ceil(high * 1.25) + 1
        if high > 2 * EXACT_COMPARE_LIMIT:
            return round_estimate(math.ceil(guess)), False, chance
    low = high // 2
    while low >= 2 and power(low) >= chance:
        high, low = low, low // 2
    while high - low > 1:
        middle = (low + high) // 2
        if power(middle) >= chance:
            high = middle
        else:
            low = middle
    for _ in range(8):  # the chance wobbles as tries are added one at a time: settle on the fewest nearby that reaches it
        if high > 2 and power(high - 1) >= chance:
            high -= 1
        else:
            break
    return high, True, power(high)


def cmd_compare_plan(args):
    conf, chance = args.confidence, args.chance
    n, exact, got = tries_to_compare(args.a_rate, args.b_rate, conf, chance)
    better, worse = max(args.a_rate, args.b_rate), min(args.a_rate, args.b_rate)
    print(f"To tell {pct(better)} from {pct(worse)} ({pct(conf)} confidence),")
    print(f"you need about {n:,} tries each ({2 * n:,} in all) to find the gap {about(chance)} of the time.")
    if exact:
        print()
        print("Tries each   Chance the test finds the gap")
        for size in [size for size in (10, 20, 40, 80, 160) if size < n] + [n]:
            print(f"   {size:>7,}   {about(chance_to_tell(size, better, worse, conf))}")
    else:
        print("(Over 400 tries each, this is the textbook estimate, not an exact count.)")
    print()
    print("These are the tries you need if your guesses at the two rates are right. A smaller real gap needs more.")
    print("If both brains can run the very same episodes (same seeds), matching them can settle it with fewer.")


BRAIN_COLS = ("brain", "policy", "model")
SUCCESS_COLS = ("success", "result", "outcome")
REASON_COLS = ("reason", "first_failure", "failure")
YES = {"1", "yes", "y", "true", "success", "pass", "ok", "win", "won"}
NO = {"0", "no", "n", "false", "failure", "fail", "loss", "lost"}


def split_reasons(cell):
    """
    One try can go wrong in more than one way. A reason cell may list several, separated by
    ; or | (for example "missed_grasp; dropped"). Returns them in the order written, each once.
    """
    seen, out = set(), []
    for part in cell.replace("|", ";").split(";"):
        name = " ".join(part.split())
        if name and name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return out


def count_reasons(cells):
    """
    Count how many failed tries each reason shows up in. `cells` holds one reason cell per failed try.
    Returns (counts, several): `several` is True when any try lists more than one reason, in which
    case the counts add up to more than the number of failed tries.
    """
    counts, several, spelling = {}, False, {}
    for cell in cells:
        names = split_reasons(cell) or ["(no reason given)"]
        several = several or len(names) > 1
        for name in names:
            key = spelling.setdefault(name.lower(), name)  # "Dropped" and "dropped" are the same reason
            counts[key] = counts.get(key, 0) + 1
    return counts, several


def separator(first_line):
    """Comma, semicolon or tab: whichever the header line uses most. Excel saves with ; in many countries."""
    counts = {mark: first_line.count(mark) for mark in (",", ";", "\t")}
    best = max(counts, key=counts.get)  # a tie goes to the comma
    return best if counts[best] else ","


def table_reader(f):
    first = f.readline()
    f.seek(0)
    return csv.DictReader(f, delimiter=separator(first))


def is_jsonl(path):
    return path.lower().endswith((".jsonl", ".ndjson"))


class jsonl_reader:
    """
    One JSON object per line, read like a CSV: each key is a column. Values that are text,
    numbers or true/false become cells (true is 1, false is 0); lists and objects are left out.
    Blank lines are skipped. Rows are numbered by their line in the file, as in a CSV.
    """
    def __init__(self, f, path):
        self.rows, names = [], []
        for line_no, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"line {line_no} of {path} is not JSON ({e.msg})") from None
            if not isinstance(obj, dict):
                raise ValueError(f"line {line_no} of {path} is not a JSON object")
            row = {}
            for k, v in obj.items():
                if isinstance(v, bool):
                    v = "1" if v else "0"
                elif isinstance(v, (int, float, str)):
                    v = str(v)
                else:
                    continue
                row[k] = v
                if k not in names:
                    names.append(k)
            self.rows.append((line_no, row))
        self.fieldnames = names

    def __iter__(self):
        return iter(self.rows)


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
        reader = table_reader(f)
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


def at_least(successes, tries, confidence=0.95):
    """
    The true success rate is at least this (exact one-sided bound, Clopper-Pearson).
    It is the highest target that `can_claim` would still say yes to, so the two always agree.
    """
    if tries <= 0 or not 0 <= successes <= tries:
        raise ValueError("need 0 <= successes <= tries and tries > 0")
    if successes == 0:
        return 0.0
    failures, alpha = tries - successes, 1 - confidence
    lo, hi = 0.0, 1.0  # failure rates: at lo the data is still plausible, at hi it is not
    for _ in range(60):
        mid = (lo + hi) / 2
        if binom_cdf(failures, tries, mid) <= alpha:
            hi = mid
        else:
            lo = mid
    return 1 - hi


def at_most(successes, tries, confidence=0.95):
    """The true success rate is at most this (the same bound, seen from the failure side)."""
    return 1 - at_least(tries - successes, tries, confidence)


def judge(successes, tries, target, confidence=0.95):
    """
    YES     the true rate is at least the target, even in the unlucky case
    NO      the true rate is below the target, even in the lucky case
    NOT YET the target sits between the two, so more tries are needed
    """
    alpha = 1 - confidence
    if binom_cdf(tries - successes, tries, 1 - target) <= alpha:
        return "YES"
    if binom_cdf(successes, tries, target) <= alpha:
        return "NO"
    return "NOT YET"


def chance_to_pass(tries, failures, true_rate):
    """The chance that a robot with this true success rate passes a plan of `tries` with at most `failures` failures."""
    return binom_cdf(failures, tries, 1 - true_rate)


def plan_words(tries, failures):
    return f"{tries:,} tries with no failures" if failures == 0 else f"{tries:,} tries with at most {failures} failure(s)"


def about(share):
    """A chance in round numbers: 'about 38%'."""
    if share >= 0.995:
        return "over 99%"
    if share < 0.005:
        return "under 1%"
    return f"about {round(100 * share)}%"


def easier_plan(target, rate, confidence, want=0.8, most=5):
    """
    The shortest plan, allowing 1 to `most` failures, that a robot truly at `rate` would pass at
    least `want` of the time. Returns (tries, failures), or None if there is none (or the plans get huge).
    """
    tries = tries_needed(target, 0, confidence)
    if tries > 1000:
        return None
    for failures in range(1, most + 1):
        tries = tries_needed(target, failures, confidence, start=tries)
        if chance_to_pass(tries, failures, rate) >= want:
            return tries, failures
    return None


def pass_chance_line(tries, allowed, target):
    """Said when a plan is made: how often a robot that IS a bit better than the target would still fail it."""
    better = target + (1 - target) / 2
    return (f"A robot better than the target can still fail this plan: one that truly succeeds {pct(better)} of the time "
            f"passes it {about(chance_to_pass(tries, allowed, better))} of the time. Allowing more failures (--failures) gives a longer test that is easier to pass.")


NEW_TEST = "Adding tries to this one until it says YES is not safe: it makes a lucky YES too likely"


def claim_verdict(successes, tries, target, confidence):
    """One sentence answering: can this robot claim at least `target` success?"""
    fails = tries - successes
    verdict = judge(successes, tries, target, confidence)
    if verdict == "YES":
        return f"YES. {fails} failure(s) in {tries} tries is enough to back up {pct(target)}."
    if verdict == "NO":
        return f"NO. {fails} failure(s) in {tries} tries: this robot is probably below {pct(target)}."
    need = f"To back up {pct(target)}, run a new test: {plan_words(tries_needed(target, 0, confidence), 0)}. {NEW_TEST}"
    if successes / tries >= target:
        return f"NOT YET. {fails} failure(s) in {tries} tries. {need}."
    return f"NOT YET. {fails} failure(s) in {tries} tries looks below {pct(target)}, but that is too few tries to be sure. {need}."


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
        print(f"   {gap_line(p, 1 - conf)}")
        if p < 1 - conf:
            print(f"   Verdict: {a} is better than {b}.")
        else:
            print(f"   Verdict: not sure yet. {a} and {b} could be equally good. Run more tries.")

    failures = [reason for _, ok, reason in runs if not ok]
    print()
    print(f"{section}. Why it failed  ({len(failures)} failed tries)")
    section += 1
    if not failures:
        print("   No failures in this file.")
    else:
        counts, several = count_reasons(failures)
        for reason, k in sorted(counts.items(), key=lambda kv: kv[1], reverse=True):
            lo, hi = success_range(k, len(failures), conf)
            print(f"   {reason:<20} {k:>4}  = {pct(k / len(failures)):>6} of failures   probably {pct(lo)} to {pct(hi)}")
        if several:
            print("   (Some tries list more than one reason, so these add up to more than 100%.)")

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

    in_order, _ = read_rows(args.file)
    drifts = []
    for brain, _ in ranked:
        mine, how = in_run_order([r for r in in_order if r["brain"] == brain])
        found = drift_check([r["ok"] for r in mine], conf)
        if found:
            drifts.append((brain, found, how))
    if drifts:
        print()
        print(f"{section}. Did the robot change during the test?")
        section += 1
        for brain, found, how in drifts:
            print(f"   {brain:<{width}}  {'HEADS UP. ' if found['moved'] else ''}{drift_line(found)}")
        print(f"   (Tries taken in {how}. Only a big change shows up: a slow slide in a short test will not.)")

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
        if args.target is not None:
            print(f"      A plan only gives its verdict once every planned try is run. To stop early safely, use: {run_as()} test")


SCORE_COLS = ("score", "reward", "return", "value", "distance", "time")


def read_scores(path):
    """Read a CSV of tries with a number each. Returns {brain: [scores]}."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = table_reader(f)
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
            number = raw.replace(",", ".") if reader.reader.dialect.delimiter != "," and "," in raw and "." not in raw else raw  # 0,85
            try:
                value = float(number)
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


def smallest_p(na, nb):
    """The smallest chance the shuffle test can ever give: every try of A above every try of B."""
    return (2 if na == nb else 1) / math.comb(na + nb, na)


def tries_each_to_settle(confidence):
    """The fewest tries of each brain for which a gap with no overlap passes the shuffle test."""
    n = 2
    while smallest_p(n, n) >= 1 - confidence:
        n += 1
    return n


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
        print(f"   {gap_line(p, 1 - conf, gap='a gap in averages this big')}")
        if p < 1 - conf:
            print(f"   Verdict: {a} is better than {b}.")
        else:
            print(f"   Verdict: not sure yet. {a} and {b} could be equally good. Run more tries.")
        floor = smallest_p(len(xa), len(xb))
        if floor >= 1 - conf:
            have = f"{len(xa)} tries each" if len(xa) == len(xb) else f"{len(xa)} and {len(xb)} tries"
            print(f"   With only {have}, even a gap with no overlap shows up {pct(floor)} of the time by chance,")
            print(f"   so this test can't settle it. Run at least {tries_each_to_settle(conf)} tries of each.")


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
    print(pass_chance_line(total, allowed, args.target))
    print(f"Order is shuffled so easy and hard spots don't bunch up (seed {args.seed}, same seed gives the same order).")
    print()
    print(f"Wrote {args.out}. For each run, put the robot's object on that spot, run it, then fill in:")
    print("   success: 1 if it worked, 0 if not")
    print("   reason:  if it failed, the first thing that went wrong (missed_grasp, dropped, ...)")
    print()
    print(f"Then: {run_as()} report {args.out} --target {args.target}")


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


def luck(p, alpha=None):
    """
    The p-value as text. 0.064 stays 0.064, a tiny one is never shown as a misleading 0.000,
    and one just under the bar (0.0496 with a 0.05 bar) is never rounded up to look like it misses.
    """
    if p < 0.0005:
        return "under 0.001"
    if alpha is not None and p < alpha <= round(p, 3):
        return f"{math.floor(p * 1e4) / 1e4:.4f}"  # cut, not rounded, so it stays under the bar
    return f"{p:.3f}"


def gap_line(p, alpha, if_same="they were equally good", gap="a gap this big"):
    """
    What a p-value means, said the right way round: how often a gap this big would show up
    if there were really no difference. (It is NOT the chance that the gap is luck.)
    """
    return f"If {if_same}, {gap} would still show up {how_often(p, alpha)} of the time (p = {luck(p, alpha)})."


def how_often(p, alpha=None):
    """A p-value as a share of the time, matching the p printed beside it (0.596 -> 59.6%)."""
    if p < 0.0005:  # the same cut-off luck() uses, so the two never disagree
        return "under 0.1%"
    share = pct(p)
    if alpha is not None and p < alpha and float(share[:-1]) >= 100 * alpha:  # 4.996% must not read as 5%
        share = f"{math.floor(p * 1e4) / 100:.2f}%"
    return share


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


def tasks_clearly_differ(counts, confidence=0.95):
    """
    Do these tasks clearly have different success rates? counts is a list of (successes, tries), one per task.

    Yes when two tasks' ranges don't overlap at all: the top of one task's range sits below the bottom of
    another's. Each range is made stricter the more tasks there are (the allowed error is shared out between
    the tasks), so a long list of small tasks doesn't trip this by luck.

    Returns (top of the weakest task's range, bottom of the strongest task's range), or None if they could
    all share one success rate. When it fires, one range over all the episodes only describes this exact
    mix of tasks: episodes from the same task are not separate evidence about a task you haven't tested.
    """
    if len(counts) < 2:
        return None
    strict = 1 - (1 - confidence) / len(counts)
    ranges = [success_range(s, n, strict) for s, n in counts]
    top_of_weakest = min(hi for _, hi in ranges)
    bottom_of_strongest = max(lo for lo, _ in ranges)
    return (top_of_weakest, bottom_of_strongest) if top_of_weakest < bottom_of_strongest else None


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
            print(f"   {gap_line(p, 1 - conf)}  (matched episodes)")
            print(f"   Ignoring the matching, p would be {luck(unmatched_p, 1 - conf)}.")
        else:
            p = unmatched_p
            print(f"   {gap_line(p, 1 - conf)}")
            if lined_up:
                print(f"   (Only {lined_up} episodes share a task and seed, so they can't be matched one to one.)")
            else:
                print("   (The runs don't share seeds, so episodes can't be matched one to one.")
                print("    Tip: run lerobot-eval with the same --seed for both and the test gets sharper.)")
        if a_s / a_n == b_s / b_n:
            print(f"   Verdict: no gap at all. {a} and {b} scored the same.")
        elif p < 1 - conf:
            print(f"   Verdict: {a} is better than {b}.")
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
            differ = tasks_clearly_differ(list(tasks.values()), conf)
            if differ:
                all_tries = sum(n for _, n in tasks.values())
                print(f"   These tasks clearly differ: the weakest succeeds at most {pct(differ[0])} of the time, the strongest at least {pct(differ[1])}.")
                print(f"   So the range in section 1 only describes this mix of tasks. For a task you haven't tested,")
                print(f"   you have {len(tasks)} tasks of evidence, not {all_tries} separate tries.")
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
        print(f"To check one checkpoint against another: {run_as()} lerobot run_a run_b")


# ---------------------------------------------------------------- lebox

LEBOX_KEY = ("suite", "version", "level", "group", "code", "episode", "seed")
LEBOX_PATH_FILLER = {"pretrained_model", "last", "checkpoints", "checkpoint", "model", "."}


def read_lebox(path):
    """
    Read the results.jsonl that a LeBox session writes (one JSON object per episode, in the
    order they were run). `path` is that file or the folder holding it.
    Returns a list of dicts: policy, task, key, ok, outcome, aborted, reason, steps_total, steps_done.
    """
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
            episodes.append({
                "policy": rec.get("policy"),
                "task": " ".join(str(x) for x in (rec.get("level"), rec.get("code") or rec.get("task") or result.get("task") or "task") if x),
                "key": key if any(k is not None for k in key[2:]) else None,
                "ok": ok,
                "outcome": outcome,
                "aborted": outcome == "aborted",
                "reason": result.get("abort_reason"),
                "steps_total": int(result.get("steps_total") or 1),
                "steps_done": int(result.get("steps_completed") or (1 if ok else 0)),
            })
    if not episodes:
        raise ValueError(f"{source} has no episodes in it")
    return episodes


def lebox_labels(names):
    """Short names for policies: the last part of a checkpoint path that tells them apart."""
    parts = {n: [p for p in str(n).replace("\\", "/").split("/") if p and p not in LEBOX_PATH_FILLER] or [str(n)] for n in names}
    for depth in range(1, 1 + max(len(p) for p in parts.values())):
        labels = {n: "/".join(p[-depth:]) for n, p in parts.items()}
        if len(set(labels.values())) == len(labels):
            return labels
    return {n: str(n) for n in names}


def lebox_groups(paths):
    """Episodes per policy. Uses the policy saved in each line, else the folder the file came from."""
    groups = {}
    folder = {p: os.path.basename(os.path.abspath(p if os.path.isdir(p) else os.path.dirname(p) or ".")) for p in paths}
    if len(set(folder.values())) < len(folder):
        folder = {p: p for p in paths}
    for p in paths:
        for e in read_lebox(p):
            groups.setdefault(e["policy"] if e["policy"] is not None else folder[p], []).append(e)
    labels = lebox_labels(list(groups))
    return {labels[k]: v for k, v in groups.items()}


def lebox_pairs(a, b):
    """Episodes both policies ran from the same planned start (same task, episode number and seed)."""
    def keyed(eps):
        out = {}
        for e in eps:
            if e["key"] is None or e["key"] in out:
                return None
            out[e["key"]] = e["ok"]
        return out
    ka, kb = keyed(a), keyed(b)
    if ka is None or kb is None:
        return []
    return [(ka[k], kb[k]) for k in sorted(ka.keys() & kb.keys(), key=str)]


def step_chain(eps):
    """
    How far episodes got in tasks with more than one step. For step i: of the episodes that
    finished every step before it, how many finished step i too. Returns [(i, got, tried)].
    """
    multi = [e for e in eps if e["steps_total"] > 1]
    chain = []
    for i in range(1, max((e["steps_total"] for e in multi), default=0) + 1):
        tried = [e for e in multi if e["steps_total"] >= i and e["steps_done"] >= i - 1]
        if tried:
            chain.append((i, sum(e["steps_done"] >= i for e in tried), len(tried)))
    return chain


def task_drift(eps):
    """
    Early against late in a session, each task compared only with itself. A LeBox suite runs its
    tasks in the same order every time, so a plain first-half / second-half split would mix up
    "the robot changed" with "the hard tasks come last". Here each task's k-th episode in its first
    half is paired with its k-th episode in its second half, and the pairs go through the matched test.
    Returns None when there are too few pairs, else (early_ok, late_ok, pairs, only_early, only_late, p).
    """
    by_task = {}
    for e in eps:
        by_task.setdefault(e["task"], []).append(e["ok"])
    pairs = []
    for outs in by_task.values():
        half = len(outs) // 2
        pairs += list(zip(outs[:half], outs[len(outs) - half:]))
    if 2 * len(pairs) < DRIFT_MIN_TRIES:
        return None
    only_early = sum(x and not y for x, y in pairs)
    only_late = sum(y and not x for x, y in pairs)
    return (sum(x for x, _ in pairs), sum(y for _, y in pairs), len(pairs), only_early, only_late,
            matched_luck(only_early, only_late))


def clean_tries_to_settle(s, f, target, confidence, most=2000):
    """How many more successes in a row would let the any-time rule say YES (None if over `most`)."""
    for extra in range(max(0, MIN_TRIES_TO_SETTLE - s - f), most + 1):
        if settled_any_time(s + extra, f, target, confidence) == "YES":
            return extra
    return None


def cmd_lebox(args):
    conf = args.confidence
    if len(set(args.results)) != len(args.results):
        raise ValueError("the same results file is listed twice")
    groups = lebox_groups(args.results)
    counted = {}
    aborted = {}
    for name, eps in groups.items():
        aborted[name] = [e for e in eps if e["aborted"]]
        counted[name] = eps if args.count_aborted else [e for e in eps if not e["aborted"]]
        if not counted[name]:
            raise ValueError(f"every episode of {name} was aborted, so there is nothing to score")

    def score(eps):
        return sum(e["ok"] for e in eps), len(eps)

    ranked = sorted(counted, key=lambda n: score(counted[n])[0] / score(counted[n])[1], reverse=True)
    width = max(len(n) for n in ranked)
    multi = len(ranked) > 1
    total = sum(len(e) for e in counted.values())
    tasks = {e["task"] for eps in counted.values() for e in eps}
    print(f"LEBOX RESULTS: {' vs '.join(ranked) if multi else ranked[0]}  "
          f"({total} episodes, {len(tasks)} task{'s' if len(tasks) != 1 else ''}, {pct(conf)} confidence)")
    n_aborted = sum(len(a) for a in aborted.values())
    if n_aborted:
        why = sorted({str(e["reason"]) for a in aborted.values() for e in a if e["reason"]})
        if args.count_aborted:
            print(f"   {n_aborted} aborted episode(s) are counted as failures (--count-aborted).")
        else:
            print(f"   {n_aborted} aborted episode(s) are left out: they were stopped from outside, not scored."
                  f"{' (' + '; '.join(why[:3]) + ')' if why else ''}")
            print("   LeBox's own report counts them, so its totals can differ. Add --count-aborted to count them as failures.")
    print()

    print("1. Success" + (" per policy" if multi else ""))
    for name in ranked:
        s, n = score(counted[name])
        lo, hi = success_range(s, n, conf)
        flag = "  <- under 20 episodes, treat with care" if n < 20 else ""
        label = f"{name:<{width}}  " if multi else ""
        print(f"   {label}{s:>4} of {n:<4} = {pct(s / n):>6}   probably {pct(lo)} to {pct(hi)}{flag}")
    section = 2

    if multi:
        a, b = ranked[0], ranked[1]
        (a_s, a_n), (b_s, b_n) = score(counted[a]), score(counted[b])
        pairs = lebox_pairs(counted[a], counted[b])
        unmatched = fisher_two_sided(a_s, a_n, b_s, b_n)
        print()
        print(f"{section}. Is {a} really better than {b}?")
        section += 1
        if len(pairs) >= 10:
            only_a = sum(x and not y for x, y in pairs)
            only_b = sum(y and not x for x, y in pairs)
            p = matched_luck(only_a, only_b)
            print(f"   {len(pairs)} episodes started from the same planned position for both, so each is compared with its twin.")
            print(f"   Both succeeded: {sum(x and y for x, y in pairs)}    Both failed: {sum(not x and not y for x, y in pairs)}")
            print(f"   Only {a} succeeded: {only_a}    Only {b} succeeded: {only_b}")
            print(f"   {gap_line(p, 1 - conf)}  (matched episodes)")
            print(f"   Ignoring the matching, p would be {luck(unmatched, 1 - conf)}.")
            if len(pairs) < min(a_n, b_n):
                print(f"   (Only the {len(pairs)} episodes both ran are matched; the rest are left out of this test.)")
        else:
            p = unmatched
            print(f"   {gap_line(p, 1 - conf)}")
            print("   (The two runs don't share planned starts, so episodes can't be matched one to one."
                  if not pairs else f"   (Only {len(pairs)} episodes share a planned start, too few to match.")
            print("    Run both policies through the same suite and seed and the test gets sharper.)")
        if a_s / a_n == b_s / b_n:
            print(f"   Verdict: no gap at all. {a} and {b} scored the same.")
        elif p < 1 - conf:
            print(f"   Verdict: {a} is better than {b}.")
        else:
            print(f"   Verdict: not sure yet. {a} and {b} could be equally good. Run more episodes.")
        if len(ranked) > 2:
            print(f"   ({len(ranked) - 2} more policies are in the file; only the top two are compared here.)")

    print()
    print(f"{section}. Why episodes failed  (LeBox's own outcome, read from the encoders, not judged by a person)")
    section += 1
    for name in ranked:
        fails = [e for e in counted[name] if not e["ok"]]
        if multi:
            print(f"   {name}:")
        if not fails:
            print("      no failures" if multi else "   no failures")
            continue
        counts = {}
        for e in fails:
            counts[e["outcome"]] = counts.get(e["outcome"], 0) + 1
        ow = max(len(o) for o in counts)
        for outcome, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
            lo, hi = success_range(c, len(fails), conf)
            print(f"   {'   ' if multi else ''}{outcome:<{ow}}  {c:>3} of {len(fails)} failures = {pct(c / len(fails)):>6}   probably {pct(lo)} to {pct(hi)}")
    if any(e["outcome"] == "late" for eps in counted.values() for e in eps if not e["ok"]):
        print("   ('late' means the goal was reached after the time limit. LeBox scores it as a failure, and so does this.)")

    chains = {name: step_chain(counted[name]) for name in ranked}
    if any(len(c) > 1 for c in chains.values()):
        print()
        print(f"{section}. How far episodes got  (tasks with more than one step)")
        section += 1
        for name in ranked:
            chain = chains[name]
            if len(chain) < 2:
                continue
            if multi:
                print(f"   {name}:")
            worst = min(chain, key=lambda c: (c[1] / c[2], -c[2]))
            for i, got, tried in chain:
                lo, hi = success_range(got, tried, conf)
                mark = "  <- weakest step" if (i, got, tried) == worst and got < tried else ""
                before = "started" if i == 1 else f"finished step {i - 1}"
                print(f"   {'   ' if multi else ''}step {i}: {got:>3} of {tried:<3} that {before} = {pct(got / tried):>6}   probably {pct(lo)} to {pct(hi)}{mark}")
        print("   (Each step counts only the episodes that got that far, so a weak late step isn't hidden by early failures.)")

    print()
    print(f"{section}. Did the robot change during the session?  (early vs late, each task compared with itself)")
    section += 1
    for name in ranked:
        d = task_drift(counted[name])
        label = f"{name}: " if multi else ""
        if d is None:
            print(f"   {label}too few repeats of the same tasks to check (need {DRIFT_MIN_TRIES // 2} pairs).")
            continue
        early, late, n, only_early, only_late, p = d
        halves = f"early {early} of {n}, late {late} of {n}"
        if p < 1 - conf:
            way = "dropped" if late < early else "rose"
            print(f"   {label}HEADS UP. Success {way} later in the session ({halves}). "
                  f"If nothing had changed, a split this lopsided would show up {how_often(p)} of the time (p = {luck(p)}).")
            print(f"   {' ' * len(label)}Check the servos (heat), the gripper and the box before trusting the numbers above.")
        else:
            print(f"   {label}No sign of a change ({halves}; p = {luck(p)}). It only catches a clear change.")

    if args.target is not None:
        t = args.target
        if not 0 < t < 1:
            raise ValueError("--target must be between 0 and 1, e.g. 0.9")
        print()
        print(f"{section}. Can you stop?  Target {pct(t)} per task, checked after every episode ({pct(conf)} confidence)")
        print("   This rule is built for checking as you go, so you can stop the moment a task is settled")
        print("   without making a lucky YES more likely. Each task is judged on its own episodes.")
        for name in ranked:
            by_task = {}
            for e in counted[name]:
                by_task.setdefault(e["task"], []).append(e["ok"])
            done, below, open_ = [], [], []
            for task, outs in by_task.items():
                s = sum(outs)
                f = len(outs) - s
                v = settled_any_time(s, f, t, conf) if len(outs) >= MIN_TRIES_TO_SETTLE else None
                (done if v == "YES" else below if v == "NO" else open_).append((task, s, len(outs)))
            if multi:
                print(f"   {name}:")
            ind = "      " if multi else "   "
            s_all, n_all = score(counted[name])
            print(f"{ind}Whole session, if its length was fixed before starting: {claim_verdict(s_all, n_all, t, conf)}")
            print(f"{ind}settled YES (clears {pct(t)}): {len(done)} task(s)    settled NO (below it): {len(below)}    keep going: {len(open_)}")
            for task, s, n in sorted(below, key=lambda x: x[1] / x[2])[:5]:
                print(f"{ind}   below: {task}  {s} of {n}")
            rows = []
            for task, s, n in open_:
                more = clean_tries_to_settle(s, n - s, t, conf)
                rows.append((more if more is not None else 10**9, task, s, n))
            rows.sort(key=lambda r: (r[0], r[1]))
            for more, task, s, n in rows[: 5 if not args.all_tasks else len(rows)]:
                need = f"at least {more} more successes in a row to settle YES" if more < 10**9 else "far from the target: it can't reach YES soon"
                print(f"{ind}   keep going: {task}  {s} of {n}, {need}")
            if len(rows) > 5 and not args.all_tasks:
                print(f"{ind}   ... and {len(rows) - 5} more. Add --all-tasks to see them.")
        print(f"   (A task needs at least {MIN_TRIES_TO_SETTLE} episodes before it can settle. Per-task numbers assume")
        print("    each episode of a task had the same chance; the drift check above is there to catch when it didn't.)")

    print()
    if not multi:
        print(f"To compare two policies: {run_as()} lebox runs/policy_a runs/policy_b")
    if args.target is None:
        print("To see which tasks are settled and which need more episodes, add --target 0.9 (or your own target).")



def pct_floor(x, keep_at_least=None):
    """
    Round a lower bound DOWN so the page never promises more than the maths does.
    If rounding would drop it under a target it really does clear, show more decimals.
    """
    for decimals in (1, 2, 3, 4):
        scale = 10**decimals
        shown = math.floor(x * 100 * scale + 1e-9) / scale
        if keep_at_least is None or x < keep_at_least or shown >= keep_at_least * 100 - 1e-12:
            break
    return f"{shown:.{decimals}f}".rstrip("0").rstrip(".") + "%"


def pct_ceil(x, keep_at_most=None):
    """Round an upper bound UP, for the same reason."""
    for decimals in (1, 2, 3, 4):
        scale = 10**decimals
        shown = math.ceil(x * 100 * scale - 1e-9) / scale
        if keep_at_most is None or x > keep_at_most or shown <= keep_at_most * 100 + 1e-12:
            break
    return f"{shown:.{decimals}f}".rstrip("0").rstrip(".") + "%"


DRIFT_MIN_TRIES = 20  # under this, each half is too small to show anything but a collapse
ORDER_COLS = ("run", "order", "try", "trial")


def in_run_order(rows):
    """
    Put tries in the order they were run. Uses a run / order / try / trial column when every row
    has a number in it, otherwise the order of the rows in the file. Returns (rows, how).
    """
    for col in ORDER_COLS:
        keys = []
        for r in rows:
            try:
                keys.append(float(r["cells"].get(col, "")))
            except ValueError:
                break
        else:
            if any(a > b for a, b in zip(keys, keys[1:])):
                return [r for _, r in sorted(zip(keys, rows), key=lambda kr: kr[0])], f"the {col} column"
            return list(rows), f"the {col} column"
    return list(rows), "the order of the rows in the file"


def drift_check(outcomes, confidence=0.95):
    """
    Did the robot change while it was being tested? Every number in this tool assumes each try had
    the same chance of working. Motors warm up, grippers wear, cameras get bumped, lights change.

    `outcomes` is True/False per try in the order they were run. Splits them into a first and a
    second half and asks how likely a gap that big is by luck (Fisher's exact test).
    Returns None under DRIFT_MIN_TRIES tries, otherwise a dict:
        first, second   (successes, tries) for each half
        luck            chance of a gap this big if nothing changed
        moved           True when that chance is under 1 - confidence
    It only catches a big change. A slow slide in a short test will not show up.
    """
    n = len(outcomes)
    if n < DRIFT_MIN_TRIES:
        return None
    half = n // 2
    a, b = sum(outcomes[:half]), sum(outcomes[half:])
    luck = fisher_two_sided(a, half, b, n - half)
    return {"first": (a, half), "second": (b, n - half), "luck": luck, "moved": luck < 1 - confidence}


def drift_line(drift):
    """The drift check in one sentence, the same on the terminal and on the page."""
    (a, an), (b, bn) = drift["first"], drift["second"]
    halves = f"first half {a} of {an}, second half {b} of {bn}"
    if not drift["moved"]:
        return f"No sign the robot changed during the test ({halves})."
    way = "dropped" if b / bn < a / an else "rose"
    return (f"The success rate {way} during the test: {halves}. If nothing had changed, a gap this big would show up "
            f"{how_often(drift['luck'])} of the time (p = {luck(drift['luck'])}). Find out what changed before trusting the verdict.")


def read_rows(path, blanks=None):
    """
    Read tries for the ship report. Takes the same CSV as `report`, or a lerobot-eval folder.
    Returns (rows, columns): each row has brain, ok, reason, spot and cells (every column, by
    lower-case name), so extra columns such as collision can be counted.
    """
    if os.path.isdir(path) or path.lower().endswith(".json"):
        episodes, _ = read_lerobot(path)
        name = os.path.basename(os.path.abspath(os.path.dirname(find_eval_info(path)) or "."))
        tasks = {task for task, _, _, _ in episodes}
        rows = [{"brain": name, "ok": ok, "reason": "", "spot": task if len(tasks) > 1 else "", "cells": {}} for task, ok, _, _ in episodes]
        return rows, {"(tasks)"} if len(tasks) > 1 else set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = jsonl_reader(f, path) if is_jsonl(path) else table_reader(f)
        if not reader.fieldnames:
            raise ValueError(f"{path} is empty")
        brain_col = pick_column(reader.fieldnames, BRAIN_COLS)
        success_col = pick_column(reader.fieldnames, SUCCESS_COLS)
        reason_col = pick_column(reader.fieldnames, REASON_COLS)
        spot_col = pick_column(reader.fieldnames, SPOT_COLS)
        if success_col is None:
            what = "key" if is_jsonl(path) else "column"
            raise ValueError(f"{path} needs a {what} called one of: {', '.join(SUCCESS_COLS)}")
        columns = {h.strip().lower() for h in reader.fieldnames if h}
        if reason_col:
            columns.add("reason")
        rows = []
        numbered = iter(reader) if isinstance(reader, jsonl_reader) else enumerate(reader, start=2)
        for line_no, row in numbered:
            raw = (row.get(success_col) or "").strip().lower()
            if raw == "":
                if blanks is not None and any((v or "").strip() for v in row.values() if isinstance(v, str)):
                    blanks.append((line_no, ((row.get(brain_col) or "").strip() if brain_col else "") or "all"))
                continue
            if raw not in YES and raw not in NO:
                raise ValueError(f"line {line_no}: '{row.get(success_col)}' is not a success value (use 1 or 0)")
            rows.append({
                "brain": ((row.get(brain_col) or "").strip() if brain_col else "") or "all",
                "ok": raw in YES,
                "reason": (row.get(reason_col) or "").strip() if reason_col else "",
                "spot": (row.get(spot_col) or "").strip() if spot_col else "",
                "cells": {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if isinstance(v, str)},
                "line": line_no,
            })
    if not rows:
        raise ValueError(f"{path} has no tries in it")
    return rows, columns


def happened(raw, line_no, column):
    """Read one cell of an event column: True, False, or None when it was left blank."""
    text = raw.strip().lower()
    if text == "":
        return None
    if text in YES:
        return True
    if text in NO:
        return False
    try:
        return float(text) > 0  # a count: 2 collisions in one try still means it happened
    except ValueError:
        raise ValueError(f"line {line_no}: '{raw}' in column {column} is not a yes/no value (use 1 or 0)") from None


def count_rare(rows, columns, name):
    """
    How often did a rare event happen? Returns (times, tries, source), or None if the file can't say.
    A column with that name is the true count. Without one, fall back on the failure reason,
    which only catches tries where this was the FIRST thing to go wrong.
    """
    if name in columns and name != "reason":
        seen = [happened(r["cells"].get(name, ""), r.get("line", 0), name) for r in rows]
        recorded = [v for v in seen if v is not None]
        if not recorded:
            raise ValueError(f"the {name} column is empty. Put 1 or 0 in it for every try.")
        return sum(recorded), len(recorded), "column"
    if "reason" in columns:
        return sum(name in [x.lower() for x in split_reasons(r["reason"])] for r in rows), len(rows), "reason"
    return None


def parse_rare(items):
    """'collision' -> ('collision', None).  'collision=0.02' or 'collision=2%' -> ('collision', 0.02)."""
    out = []
    for item in items:
        name, _, limit = item.partition("=")
        name = name.strip().lower()
        if not name:
            raise ValueError("--rare needs a name, e.g. --rare collision or --rare collision=0.02")
        if limit.strip() == "":
            out.append((name, None))
            continue
        limit = limit.strip()
        try:
            value = float(limit[:-1]) / 100 if limit.endswith("%") else float(limit)
        except ValueError:
            raise ValueError(f"--rare {item}: '{limit}' is not a number. Use e.g. {name}=0.02 or {name}=2%.") from None
        if not 0 < value < 1:
            raise ValueError(f"--rare {item}: the limit must be between 0 and 1, e.g. {name}=0.02 or {name}=2%")
        out.append((name, value))
    if len({n for n, _ in out}) != len(out):
        raise ValueError("--rare lists the same name twice")
    return out


def ship_facts(rows, columns, brain, target, confidence, rare, unfinished=0):
    """
    Everything the ship report says, worked out once so the terminal and the page can't disagree.
    `unfinished` is how many planned tries were left blank. A plan stopped part-way can't use the
    ordinary verdict (stopping when it looks good makes a lucky YES too likely), so it is judged
    by the any-time rule that `howsure test` stops on.
    """
    n = len(rows)
    s = sum(r["ok"] for r in rows)
    low, high = at_least(s, n, confidence), at_most(s, n, confidence)
    success_verdict = judge(s, n, target, confidence)
    if unfinished:
        early = settled_any_time(s, n - s, target, early_stop_confidence(confidence)) if n >= MIN_TRIES_TO_SETTLE else None
        success_verdict = early or "NOT YET"

    settle = []
    if unfinished and success_verdict != "NOT YET":
        settle.append(f"Settled early, by the stopping rule that is safe to check after every try. The {unfinished} planned tries left were not needed.")
    elif unfinished:
        settle.append(f"Finish the plan: {unfinished} of {n + unfinished} planned tries are still to run.")
        settle.append("A plan stopped part-way has no verdict unless the any-time stopping rule (the one `howsure test` uses) has settled, and it has not.")
    elif success_verdict == "YES":
        settle.append(f"Settled. This data backs up any target up to {pct_floor(low)}.")
    elif success_verdict == "NO":
        settle.append(f"Settled. Even in the lucky case the true rate is under {pct(target)}.")
        settle.append(f"The highest target this data could back up today is {pct_floor(low)}.")
    else:
        rate, fewest = s / n, tries_needed(target, 0, confidence)
        settle.append("Don't add tries to this test until it says YES: that makes a lucky YES too likely. Run a new, planned test instead.")
        line = f"Fewest tries: a new test of {plan_words(fewest, 0)}."
        chance = chance_to_pass(fewest, 0, rate)
        if target < rate < 1:
            line += f" A robot truly at the measured {pct(rate)} would pass that {about(chance)} of the time."
        settle.append(line)
        if rate == target:
            settle.append(f"The measured rate sits exactly on the target. The robot has to do better than {pct(target)} to ever prove it.")
        elif rate < target:
            settle.append(f"The measured {pct(rate)} is under the target, so a new test would most likely fail too. Improve the robot first.")
        elif rate < 1 and chance < 0.8:
            plan = easier_plan(target, rate, confidence)
            if plan:
                settle.append(f"For a better chance, allow failures: {plan_words(*plan)} would pass {about(chance_to_pass(*plan, rate))} of the time at that rate.")
            else:
                settle.append("For a better chance of passing, plan a longer test that allows some failures.")

    events, hints = [], []
    for name, limit in rare:
        counted = count_rare(rows, columns, name)
        if counted is None:
            hints.append(f"No {name} column and no failure reasons in this file, so nothing can be said about {name}. Add a column called {name} (1 or 0 per try).")
            continue
        k, tries, source = counted
        event = {"name": name, "times": k, "tries": tries, "source": source, "limit": limit,
                 "worst": at_most(k, tries, confidence), "verdict": None, "settle": None}
        if limit is not None:
            event["verdict"] = judge(tries - k, tries, 1 - limit, confidence)  # "no event" plays the part of success
            if source == "reason" and event["verdict"] != "NO":
                # A reason is only written for a failed try, so a collision on a try that still worked is never
                # counted. Missing records are not evidence it didn't happen: a NO stands, a YES can't be earned.
                event["verdict"] = "NOT YET"
                event["settle"] = (f"Counting {name} from failure reasons can miss it, so this limit can't be met that way. "
                                   f"Add a {name} column (1 or 0 for every try) to settle it.")
            elif event["verdict"] == "NOT YET":
                event["settle"] = f"A new test of {tries_needed(1 - limit, 0, confidence):,} tries with no {name} would back up this limit."
        if source == "reason":
            hints.append(f"{name} is counted from the failure reason, which only records what someone wrote down for a failed try. "
                         f"It can undercount. For a true count add a column called {name} (1 or 0 per try).")
        elif tries < len(rows):
            hints.append(f"{len(rows) - tries} tries have no value in the {name} column and are left out of its count.")
        events.append(event)

    limited = [e for e in events if e["verdict"]]
    if limited:  # with limits in play, say which line is about what
        settle = [f"Success target: {line}" for line in settle]
        for e in limited:
            if e["verdict"] == "NOT YET":
                settle.append(f"{e['name']} limit: {e['settle']}")
            elif e["verdict"] == "NO":
                settle.append(f"{e['name']} limit: settled as NO. It happens too often for a {pct(e['limit'])} limit.")
            else:
                settle.append(f"{e['name']} limit: settled as YES.")
    verdicts = [success_verdict] + [e["verdict"] for e in events if e["verdict"]]
    overall = "NO" if "NO" in verdicts else "YES" if all(v == "YES" for v in verdicts) else "NOT YET"
    stopped = f"Stopped at {n} of {n + unfinished} planned tries"
    if overall == "YES":
        if unfinished:
            why = f"{stopped}, because the stopping rule that is safe to check after every try had settled: the true success rate clears the {pct(target)} target."
        else:
            why = f"With {pct(confidence)} confidence the true success rate is at least {pct_floor(low, target)}, which clears the {pct(target)} target."
        if len(verdicts) > 1:
            why += " Every rare-failure limit is met too."
    elif success_verdict == "NO" and unfinished:
        why = f"{stopped}, because the stopping rule that is safe to check after every try had settled: the true success rate is under the {pct(target)} target."
    elif success_verdict == "NO":
        why = f"With {pct(confidence)} confidence the true success rate is at most {pct_ceil(high, target)}, which is under the {pct(target)} target."
    elif overall == "NO":
        bad = next(e for e in events if e["verdict"] == "NO")
        why = f"{bad['name']} happened in {bad['times']} of {bad['tries']} tries, which is over the {pct(bad['limit'])} limit even in the lucky case."
    elif success_verdict == "NOT YET" and unfinished:
        why = f"{stopped}, before the plan was finished and before the early-stopping rule had settled. There is no verdict until the plan is finished."
    elif success_verdict == "NOT YET":
        why = (f"The true success rate is at least {pct_floor(low, target)} and at most {pct_ceil(high, target)} (each with {pct(confidence)} confidence). "
               f"The {pct(target)} target sits between the two, so these tests can't say yes or no yet.")
    else:
        open_ones = [e for e in events if e["verdict"] == "NOT YET"]
        names = ", ".join(e["name"] for e in open_ones)
        if all(e["source"] == "reason" for e in open_ones):
            why = f"The success target is met, but the limit on {names} needs its own column: failure reasons alone can miss it."
        else:
            why = f"The success target is met, but there are not enough tries yet to back up the limit on: {names}."

    reasons, several = {}, False
    if any(r["reason"] for r in rows if not r["ok"]):  # with no reasons written down there is nothing to break down
        reasons, several = count_reasons([r["reason"] for r in rows if not r["ok"]])
    drift = None
    if rows and "line" in rows[0]:  # a CSV keeps the order the tries were run in; a lerobot folder does not
        ordered, order_by = in_run_order(rows)
        drift = drift_check([r["ok"] for r in ordered], confidence)
        if drift:
            drift["order_by"] = order_by
    spots = {}
    for r in rows:
        if r["spot"]:
            a, b = spots.get(r["spot"], (0, 0))
            spots[r["spot"]] = (a + r["ok"], b + 1)

    return {
        "brain": brain, "tries": n, "successes": s, "target": target, "confidence": confidence, "unfinished": unfinished,
        "low": low, "high": high, "success_verdict": success_verdict, "verdict": overall, "why": why,
        "settle": settle, "events": events, "hints": hints, "drift": drift,
        "reasons": sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0])), "several_reasons": several,
        "spots": sorted(((k, v) for k, v in spots.items() if v[0] < v[1]), key=lambda kv: (kv[1][0] / kv[1][1], kv[0])) if len(spots) >= 2 else [],
        "spot_count": len(spots), "spot_word": "task" if "(tasks)" in columns else "spot",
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

STATUS_LOOK = {  # the status colour never carries the verdict alone: each has its own mark and word
    "YES": ("var(--good)", "#ffffff", "&#10003;"),
    "NOT YET": ("var(--warning)", "#0b0b0b", "?"),
    "NO": ("var(--critical)", "#ffffff", "&#10005;"),
}


def spot_note(facts):
    shown, failing, tested = min(len(facts["spots"]), 5), len(facts["spots"]), facts["spot_count"]
    word = facts["spot_word"]
    parts = []
    if failing > shown:
        parts.append(f"{failing - shown} more {word}s with failures are not shown.")
    if tested > failing:
        clean = tested - failing
        parts.append(f"The other {clean} {word}{'s' if clean != 1 else ''} succeeded every time.")
    parts.append(f"Few tries per {word}: use this to see where to look, not to prove anything.")
    return " ".join(parts)


def range_picture(facts):
    """A strip from 0% to 100% showing where the true rate could be, with the target marked on it."""
    e = html.escape
    width, left, right, y = 600, 12, 588, 46
    span = right - left

    def x(rate):
        return left + span * rate

    low, high, target = facts["low"], facts["high"], facts["target"]
    measured = facts["successes"] / facts["tries"]
    low_text, high_text = pct_floor(low, target), pct_ceil(high, target)
    band_w = max(x(high) - x(low), 3)
    target_anchor = "start" if x(target) < 70 else "end" if x(target) > width - 70 else "middle"
    low_anchor = "start" if x(low) < width / 2 else "end"
    high_anchor = "start" if x(high) < width / 2 else "end"
    ticks = "".join(
        f'<line x1="{x(t):.1f}" y1="{y + 15}" x2="{x(t):.1f}" y2="{y + 20}" stroke="var(--line)" stroke-width="1"/>'
        f'<text class="quiet" x="{x(t):.1f}" y="{y + 33}" text-anchor="{"start" if t == 0 else "end" if t == 1 else "middle"}">{int(t * 100)}%</text>'
        for t in (0, 0.25, 0.5, 0.75, 1)
    )
    summary = f"True success rate between {low_text} and {high_text}; measured {pct(measured)}; target {pct(target)}."
    return (
        f'<svg viewBox="0 0 {width} 122" role="img" aria-label="{e(summary)}">'
        f'<rect x="{left}" y="{y}" width="{span}" height="14" rx="4" fill="var(--panel)" stroke="var(--line)"/>'
        f'<rect x="{x(low):.1f}" y="{y}" width="{band_w:.1f}" height="14" rx="4" fill="var(--band)">'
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


def file_fingerprint(path):
    """
    The first 12 characters of the data file's SHA-256. Change one cell and it changes, so anyone
    holding the file can check that a report was really made from it.
    """
    if os.path.isdir(path):
        path = find_eval_info(path)
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


def ship_audit(args):
    """What a reader needs to check a ship report: tool version, when, which file, and the command to run again."""
    parts = ["python", "howsure.py"]
    if args.confidence != 0.95:
        parts += ["--confidence", f"{args.confidence:g}"]
    parts += ["ship", os.path.basename(os.path.abspath(args.file)), "--target", f"{args.target:g}"]  # no folders: they can hold a name
    if args.brain:
        parts += ["--brain", args.brain]
    for item in args.rare or []:
        parts += ["--rare", item]
    return {
        "version": VERSION, "made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "file": os.path.basename(os.path.abspath(args.file)), "fingerprint": file_fingerprint(args.file),
        "command": shlex.join(parts),
    }


def ship_page(facts, source, conditions, audit=None, target_from=""):
    """The one-page report as a single HTML file: no scripts, no downloads, prints on one page."""
    e = html.escape
    conf, target = facts["confidence"], facts["target"]
    n, s = facts["tries"], facts["successes"]
    colour, on_colour, mark = STATUS_LOOK[facts["verdict"]]
    tries_run = f"{n} of {n + facts['unfinished']} planned tries run" if facts["unfinished"] else f"{n} tries"
    missing = [what for what, said in (("the test conditions", conditions), ("who set the target", target_from)) if not said]
    out = [
        "<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Ship report: {e(facts['brain'])}</title>", f"<style>{SHIP_CSS}</style></head><body><main>",
        f"<h1>Ship report: {e(facts['brain'])}</h1>",
        f'<div class="meta">{e(os.path.basename(os.path.abspath(source)))} &middot; {tries_run} &middot; '
        f"{e(datetime.date.today().isoformat())} &middot; {e(pct(conf))} confidence</div>",
        f'<div class="meta">Conditions: {e(conditions) if conditions else "not recorded"}</div>',
        f'<div class="meta">Target set by: {e(target_from) if target_from else "not recorded"}</div>',
        f'<div class="verdict" style="--status:{colour}; --onstatus:{on_colour}"><div class="badge" aria-hidden="true">{mark}</div>'
        f"<div><b>{e(facts['verdict'])}</b><span>Target: at least {e(pct(target))} success. {e(facts['why'])}</span></div></div>",
        f'<p class="note"><b>{e(DISCLAIMER)}</b></p>',
    ]
    if missing:
        out.append(f'<p class="note">Not recorded: {" and ".join(missing)}. Without {"them" if len(missing) > 1 else "it"}, a reader can\'t tell what this verdict covers.</p>')
    drift = facts.get("drift")
    if drift and drift["moved"]:
        out.append(f'<p class="note"><b>Heads up: {e(drift_line(drift))}</b> Order used: {e(drift["order_by"])}.</p>')
    out += [
        "<h2>Success</h2>", '<div class="tiles">',
        f'<div class="tile"><small>Measured</small><strong>{e(pct(s / n))}</strong><small>{s} of {n} tries</small></div>',
        f'<div class="tile"><small>True rate is at least</small><strong>{e(pct_floor(facts["low"], target))}</strong><small>the unlucky case</small></div>',
        f'<div class="tile"><small>True rate is at most</small><strong>{e(pct_ceil(facts["high"], target))}</strong><small>the lucky case</small></div>',
        "</div>", range_picture(facts),
    ]
    if drift and not drift["moved"]:
        out.append(f'<p class="note">{e(drift_line(drift))}</p>')
    out += [
        "<h2>What would settle it</h2>", "<ul>" + "".join(f"<li>{e(line)}</li>" for line in facts["settle"]) + "</ul>",
    ]
    if facts["events"] or facts["hints"]:
        out.append("<h2>Rare failures</h2>")
    if facts["events"]:
        out.append('<table><tr><th>What</th><th class="num">Seen</th><th class="num">Could be as high as</th><th>Limit</th></tr>')
        for ev in facts["events"]:
            if ev["limit"] is None:
                limit = "none set"
            else:
                limit = f"at most {pct(ev['limit'])}: {ev['verdict']}"
            out.append(
                f'<tr><td>{e(ev["name"])}</td><td class="num">{ev["times"]} of {ev["tries"]} = {e(pct(ev["times"] / ev["tries"]))}</td>'
                f'<td class="num">{e(pct_ceil(ev["worst"]))}</td><td>{e(limit)}</td></tr>'
            )
        out.append("</table>")
    out += [f'<p class="note">{e(h)}</p>' for h in facts["hints"]]
    out.append('<div class="pair">')
    if facts["reasons"]:
        out.append(f"<section><h2>Why it failed ({n - s} failed tries)</h2>")
        what = "What went wrong" if facts.get("several_reasons") else "First thing that went wrong"
        out.append(f'<table><tr><th>{what}</th><th class="num">Seen, of all tries</th><th class="num">Could be as high as</th></tr>')
        for reason, k in facts["reasons"][:5]:
            out.append(f'<tr><td>{e(reason)}</td><td class="num">{k} of {n} = {e(pct(k / n))}</td>'
                       f'<td class="num">{e(pct_ceil(at_most(k, n, conf)))}</td></tr>')
        out.append("</table>")
        if len(facts["reasons"]) > 5:
            out.append(f'<p class="note">{len(facts["reasons"]) - 5} less common reasons are not shown.</p>')
        if facts.get("several_reasons"):
            out.append(f'<p class="note">Some tries list more than one reason, so the rows add up to more than the {n - s} failed tries.</p>')
        out.append("</section>")
    if facts["spots"]:
        out.append(f"<section><h2>Weakest {facts['spot_word']}s ({facts['spot_count']} tested)</h2>")
        out.append(f'<table><tr><th>{facts["spot_word"].capitalize()}</th><th class="num">Succeeded</th></tr>')
        for spot, (a, b) in facts["spots"][:5]:
            out.append(f'<tr><td>{e(spot)}</td><td class="num">{a} of {b} = {e(pct(a / b))}</td></tr>')
        out.append("</table>")
        out.append(f'<p class="note">{e(spot_note(facts))}</p>')
        out.append("</section>")
    out.append("</div>")
    out += [
        "<footer>",
        f"How to read it: YES means that even in the unlucky case the true rate clears the target. NO means that even in the "
        f"lucky case it does not. NOT YET means the target is in between. Each bound is an exact "
        f"one-sided binomial bound at {e(pct(conf))} confidence. It assumes every try had the same chance of success and no try "
        f"affected another; where that is not true, the real range is wider. Made with howsure.",
    ]
    if audit:
        out.append(
            f'<div class="audit">Audit: howsure {e(audit["version"])} &middot; made {e(audit["made"])} &middot; data file '
            f'{e(audit["file"])}, SHA-256 starts {e(audit["fingerprint"])} &middot; to check, run: <code>{e(audit["command"])}</code></div>'
        )
    out += ["</footer>", "</main></body></html>"]
    return "\n".join(out)


def cmd_ship(args):
    conf, target = args.confidence, args.target
    if not 0 < target < 1:
        raise ValueError("--target must be between 0 and 1, e.g. 0.9")
    blanks = []
    rows, columns = read_rows(args.file, blanks=blanks)
    brains = sorted({r["brain"] for r in rows})
    if args.brain:
        if args.brain not in brains:
            raise ValueError(f"no brain called '{args.brain}' in {args.file}. It has: {', '.join(brains)}")
        brain = args.brain
    elif len(brains) == 1:
        brain = brains[0]
    else:
        raise ValueError(f"{args.file} has {len(brains)} brains ({', '.join(brains)}). A ship report is about one: add --brain NAME")
    rows = [r for r in rows if r["brain"] == brain]
    asked = parse_rare(args.rare or [])
    if asked:
        for name, _ in asked:
            if name not in columns and "reason" not in columns:
                raise ValueError(f"--rare {name}: this file has no {name} column and no failure reasons to count it from")
        rare = asked
    else:
        rare = [("collision", None)] if columns - {"(tasks)"} else []  # a lerobot folder records neither, so stay quiet
    unfinished = sum(1 for _, whose in blanks if whose == brain)
    facts = ship_facts(rows, columns, brain, target, conf, rare, unfinished)
    n, s = facts["tries"], facts["successes"]

    print(f"SHIP REPORT: {args.file}  ({brain}, {n} tries, {pct(conf)} confidence)")
    print()
    print(f"Verdict: {facts['verdict']}")
    print(f"Target:  at least {pct(target)} success")
    print(f"Set by:  {args.target_from or 'not recorded (add --target-from to say who chose this target and why)'}")
    print(f"Why:     {facts['why']}")
    print()
    print("1. Success")
    print(f"   Measured:  {s} of {n} = {pct(s / n)}")
    print(f"   At least:  {pct_floor(facts['low'], target)}   (the unlucky case)")
    print(f"   At most:   {pct_ceil(facts['high'], target)}   (the lucky case)")
    if n < 20:
        print("   Under 20 tries: the range is very wide, so almost any target will come out NOT YET.")
    if facts["drift"]:
        print(f"   Drift:     {'HEADS UP. ' if facts['drift']['moved'] else ''}{drift_line(facts['drift'])}")
        if facts["drift"]["moved"]:
            print(f"              (Tries taken in {facts['drift']['order_by']}. If that is not the order they were run in, ignore this.)")
    print()
    print("2. What would settle it")
    for line in facts["settle"]:
        print(f"   {line}")
    section = 3
    if facts["events"] or facts["hints"]:
        print()
        print(f"{section}. Rare failures")
        section += 1
        for ev in facts["events"]:
            line = f"   {ev['name']}: {ev['times']} of {ev['tries']} tries = {pct(ev['times'] / ev['tries'])}   could be as high as {pct_ceil(ev['worst'])}"
            if ev["limit"] is not None:
                line += f"   limit {pct(ev['limit'])}: {ev['verdict']}"
            print(line)
            if ev["settle"]:
                print(f"      {ev['settle']}")
        for hint in facts["hints"]:
            print(f"   ({hint})")
    if facts["reasons"]:
        print()
        print(f"{section}. Why it failed  ({n - s} failed tries)")
        section += 1
        for reason, k in facts["reasons"][:5]:
            print(f"   {reason:<20} {k:>4} of {n} tries = {pct(k / n):>6}   could be as high as {pct_ceil(at_most(k, n, conf))}")
        if len(facts["reasons"]) > 5:
            print(f"   ... and {len(facts['reasons']) - 5} less common reasons.")
        if facts["several_reasons"]:
            print(f"   (Some tries list more than one reason, so these add up to more than the {n - s} failed tries.)")
    if facts["spots"]:
        print()
        print(f"{section}. Weakest {facts['spot_word']}s  ({facts['spot_count']} {facts['spot_word']}s tested)")
        section += 1
        wide = max(len(spot) for spot, _ in facts["spots"][:5])
        for spot, (a, b) in facts["spots"][:5]:
            print(f"   {spot:<{max(wide, 10)}} {a} of {b} = {pct(a / b)}")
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


MIN_TRIES_TO_SETTLE = 10  # the maths could call it sooner, but a cold robot or a bumped camera can ruin the first few tries
REASONS = ["missed_grasp", "near_miss", "dropped", "wrong_place", "stuck_or_timeout", "collision", "other"]
PLAN_FIELDS = ["run", "brain", "spot", "success", "reason", "notes"]


def settled_any_time(successes, failures, target, confidence=0.95):
    """
    A verdict you are allowed to check after EVERY try. Returns "YES", "NO" or None (keep going).

    The ordinary test (`judge`) is only honest if you fix the number of tries first. If you peek
    after each try and stop the moment it says YES, you will get a lucky YES far too often.
    This rule is built for peeking. It keeps a running score of how much better the results fit
    "the true rate is above the target" than "it sits exactly on the target" (and the same for
    below). A robot that is not above the target has less than a 1 - confidence chance of EVER
    pushing that score past 1 / (1 - confidence), however long you test (Ville's inequality).
    The price: it needs more tries than a fixed plan. 43 clean tries for 90%, not 29.
    """
    n = successes + failures
    if n == 0:
        return None
    bar = math.log(1 / (1 - confidence))
    log_at_target = successes * math.log(target) + failures * math.log(1 - target)
    # log of the area under (rate ** successes) * ((1 - rate) ** failures), over all rates from 0 to 1
    log_area = math.lgamma(successes + 1) + math.lgamma(failures + 1) - math.lgamma(n + 2)
    # `above` is the share of that area lying above the target. Its log is used below, so when the
    # results sit under the target and the share is tiny, it has to be worked out as a tiny number.
    if n + 1 > 1000 and successes < (n + 1) * target:
        above = lower_tail(successes, n + 1, target)
    else:
        above = binom_cdf(successes, n + 1, target)
    below = 1 - above
    if above > 0 and log_area + math.log(above) - math.log(1 - target) - log_at_target >= bar:
        return "YES"
    if below > 0 and log_area + math.log(below) - math.log(target) - log_at_target >= bar:
        return "NO"
    return None


def early_stop_confidence(confidence):
    """
    The helper can end two ways: an early stop, or the ordinary verdict when the plan is finished.
    Two ways to be wrong add up, so the early stop gets a stricter bar (99% when you ask for 95%).
    The total chance of a wrong answer is then at most 6% on paper, and came out under 5% in every
    simulated plan.
    """
    return 1 - (1 - confidence) / 5


def read_plan(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = table_reader(f)
        missing = [c for c in PLAN_FIELDS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path} is not a test checklist (no column called {missing[0]}). Make one with: {run_as()} plan")
        rows = [{c: (row.get(c) or "").strip() for c in PLAN_FIELDS} for row in reader]
    if not rows:
        raise ValueError(f"{path} has no tries in it")
    for i, row in enumerate(rows, start=2):
        if row["success"] not in ("", "0", "1"):
            raise ValueError(f"{path} line {i}: success must be 1, 0 or empty, not '{row['success']}'")
    return rows


def save_plan(path, rows):
    """Write to a spare file first, then swap it in, so a crash or power cut never leaves half a file."""
    spare = path + ".saving"
    with open(spare, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=PLAN_FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(spare, path)


def ask(prompt):
    """One line from the person at the keyboard; None when there is nobody there to answer."""
    try:
        return input(prompt).strip()
    except EOFError:
        return None


def ask_reason():
    print("   What went wrong? More than one thing: put ; between them, first one first (like 1;3).")
    print("   " + "   ".join(f"{i} {name}" for i, name in enumerate(REASONS, 1)))
    answer = ask("   Number, or type your own (Enter to skip): ")
    if not answer:
        return ""
    names = []
    for part in split_reasons(answer.replace(",", " ")):  # a comma would break the CSV column
        names.append(REASONS[int(part) - 1] if part.isdigit() and 1 <= int(part) <= len(REASONS) else part)
    return "; ".join(split_reasons("; ".join(names)))


def test_status(rows, target, confidence, final=False):
    """
    One line per brain: the score so far and whether the any-time rule has settled it.
    `final` is for a finished plan, where the ordinary verdict takes over: just the score.
    """
    lines, verdicts = [], {}
    brains = sorted({r["brain"] for r in rows})
    for brain in brains:
        done = [r for r in rows if r["brain"] == brain and r["success"] != ""]
        s = sum(r["success"] == "1" for r in done)
        n = len(done)
        if n == 0:
            verdicts[brain] = None
            continue
        verdicts[brain] = settled_any_time(s, n - s, target, early_stop_confidence(confidence)) if n >= MIN_TRIES_TO_SETTLE else None
        label = f"{brain}: " if len(brains) > 1 else ""
        state = {"YES": f"settled: YES, it clears {pct(target)}", "NO": f"settled: NO, it is below {pct(target)}", None: "not settled yet"}[verdicts[brain]]
        lines.append(f"   {label}{s} of {n} = {pct(s / n)}" if final else f"   {label}{s} of {n} so far = {pct(s / n)}   ({state})")
    return lines, verdicts


def plan_is_lost(rows, brain, target, confidence):
    """True when this brain can no longer finish its plan with a YES, even if every try left works."""
    mine = [r for r in rows if r["brain"] == brain]
    failures = sum(r["success"] == "0" for r in mine)
    return not can_claim(failures, len(mine), target, confidence)


def cmd_test(args):
    conf, target = args.confidence, args.target
    if not 0 < target < 1:
        raise ValueError("--target must be between 0 and 1, e.g. 0.9")
    path = args.file
    if os.path.exists(path):
        rows = read_plan(path)
        done = sum(r["success"] != "" for r in rows)
        print(f"Picking up {path}: {done} of {len(rows)} tries already done.")
    else:
        spots = SPOT_GROUPS.get(args.spots.lower()) or parse_list(args.spots)
        if not spots:
            raise ValueError("--spots needs a group (training, between, outside, all) or a list like T1,T2,T3")
        if len(set(spots)) != len(spots):
            raise ValueError("--spots lists the same spot twice")
        brains = parse_list(args.brains) or ["robot"]
        rows, total, per_spot, allowed = make_plan(target, args.failures, conf, spots, brains, args.seed)
        rows = [{c: str(r[c]) for c in PLAN_FIELDS} for r in rows]
        save_plan(path, rows)
        print(f"New test: {len(rows)} tries to prove at least {pct(target)} success ({pct(conf)} confidence).")
        print(f"Pass rule: at most {allowed} failure(s) in {total} tries{' per brain' if len(brains) > 1 else ''}.")
        print(pass_chance_line(total, allowed, target))
        print(f"Saved as {path}. You can quit any time and carry on later with the same command.")
    print("For each try: y = it worked, n = it failed, u = undo the last one, q = quit.")
    print()

    several = len({r["brain"] for r in rows}) > 1
    stopped_early = False
    warned = {b for b in {r["brain"] for r in rows} if plan_is_lost(rows, b, target, conf)}  # already known when carrying on
    while True:
        todo = [i for i, r in enumerate(rows) if r["success"] == ""]
        lines, verdicts = test_status(rows, target, conf)
        if not args.keep_going and todo and all(v is not None for v in verdicts.values()):
            stopped_early = True
            break
        if not todo:
            break
        i = todo[0]
        row = rows[i]
        who = f" with {row['brain']}" if several else ""
        answer = ask(f"Try {len(rows) - len(todo) + 1} of {len(rows)}: put the object on {row['spot']}{who}. Did it work? [y/n/u/q] ")
        if answer is None or answer.lower() in ("q", "quit"):
            break
        answer = answer.lower()
        if answer in ("u", "undo"):
            filled = [j for j, r in enumerate(rows) if r["success"] != ""]
            if not filled:
                print("   Nothing to undo yet.")
                continue
            last = filled[-1] if filled[-1] < i else max(filled)
            rows[last]["success"], rows[last]["reason"] = "", ""
            save_plan(path, rows)
            print(f"   Undone: the try on {rows[last]['spot']} is open again.")
            continue
        if answer in YES:
            row["success"], row["reason"] = "1", ""
        elif answer in NO:
            row["success"], row["reason"] = "0", ask_reason()
        else:
            print("   Type y if it worked or n if it failed.")
            continue
        save_plan(path, rows)
        for line in test_status(rows, target, conf)[0]:
            print(line)
        brain = row["brain"]
        if brain not in warned and plan_is_lost(rows, brain, target, conf):
            warned.add(brain)
            mine = [r for r in rows if r["brain"] == brain]
            fails = sum(r["success"] == "0" for r in mine)
            name = f" for {brain}" if several else ""
            print(f"   Heads up: this plan can no longer end in YES{name}. {fails} failure(s) in {len(mine)} tries is too many to back up {pct(target)},")
            print("   even if every try left works. Keep going to see where it fails, or stop (q) and fix the robot first.")

    done = [r for r in rows if r["success"] != ""]
    print()
    if not done:
        print(f"Nothing recorded yet. Run the same command again when you are ready: it is saved in {path}.")
        return
    left = len(rows) - len(done)
    lines, verdicts = test_status(rows, target, conf, final=not left)
    if stopped_early:
        print("You can stop here. The answer is settled, and this rule is safe to check after every try:")
    elif left:
        print(f"Stopped with {left} tries to go. Everything so far is saved in {path}:")
    else:
        print("All tries done:")
    for line in lines:
        print(line)
    if stopped_early and left:
        print(f"   ({left} planned tries were not needed. Add --keep-going if you want to run them anyway.)")
    if not left:  # the whole plan was run, so the ordinary fixed-plan verdict applies
        print()
        print(f"Can you claim at least {pct(target)} success? ({pct(conf)} confidence)")
        for brain in sorted(verdicts):
            mine = [r for r in rows if r["brain"] == brain]
            label = f"{brain}: " if several else ""
            print(f"   {label}{claim_verdict(sum(r['success'] == '1' for r in mine), len(mine), target, conf)}")
    print()
    brain_flag = f" --brain {sorted(verdicts)[0]}" if several else ""
    print(f"For the full verdict and the one-page report: {run_as()} ship {path} --target {target:g}{brain_flag}")


# ---------------------------------------------------------------- history: log each version, then check the newest

HISTORY_FILE = "howsure_history.json"
MATCH_COLS = ("seed", "episode", "placement", "setup", "scene", "case") + SPOT_COLS
FIRST_LOOK_SHARE = 0.8  # the first look at two versions gets this share of the allowed false alarms


def look_bar(confidence, look):
    """
    The bar a p-value has to get under on the 1st, 2nd, 3rd... look at the same two versions.

    Checking, adding tries and checking again is peeking: every extra look is one more chance for
    luck to produce a "real" gap. So the allowed chance of a false alarm (5% at 95% confidence) is
    shared out between the looks: 80% of it to the first, then half of what is left each time.
        look 1: 0.04    look 2: 0.005    look 3: 0.0025    look 4: 0.00125 ...
    However many looks are taken these add up to at most 0.05, so the chance that ANY of them
    raises a false alarm stays under 5%. The price: a second look needs a clearer gap than a first.
    """
    alpha = 1 - confidence
    if look <= 1:
        return alpha * FIRST_LOOK_SHARE
    return alpha * (1 - FIRST_LOOK_SHARE) / 2 ** (look - 1)


def match_tries(old, new):
    """
    Pair each try of the old version with the try of the new version run on the same setup (the
    same seed, placement, spot...). Each try is (success, key, reason). Returns (pairs, lined_up):
    pairs is a list of (old_success, new_success), or None when the two tests can't be matched one
    to one, and lined_up is how many tries do share a setup.

    When a setup was run several times, the 1st old try there goes with the 1st new try there, the
    2nd with the 2nd, and so on. That is fair: if the two versions were equally good on a setup,
    either one of a pair is as likely to be the one that worked.
    """
    if any(key is None for _, key, _ in old) or any(key is None for _, key, _ in new):
        return None, 0
    waiting, count_old, count_new = {}, {}, {}
    for ok, key, _ in old:
        waiting.setdefault(key, []).append(ok)
        count_old[key] = count_old.get(key, 0) + 1
    for _, key, _ in new:
        count_new[key] = count_new.get(key, 0) + 1
    lined_up = sum(min(n, count_new.get(key, 0)) for key, n in count_old.items())
    if count_old != count_new:
        return None, lined_up
    taken = {}
    pairs = []
    for ok, key, _ in new:
        i = taken.get(key, 0)
        pairs.append((waiting[key][i], ok))
        taken[key] = i + 1
    return pairs, lined_up


def check_facts(old, new, confidence=0.95, margin=0.1, look=1, plan=True):
    """
    Is the new version worse than the old one, better, about the same, or is it too early to say?
    `old` and `new` are lists of tries, each (success, key, reason). Returns a dict:

        old, new      (successes, tries) for each version
        pairs         the matched (old, new) pairs, or None if every try is treated as independent
        lined_up      how many tries share a setup (useful when they could not all be matched)
        only_old, only_new   matched setups where just one of the two worked (None if not matched)
        p             how often a gap this big shows up when nothing changed
        bar           what p has to get under on this look (see look_bar)
        gap           (new minus old, low, high) as shares
        verdict       "WORSE", "BETTER", "NO REAL CHANGE" or "CAN'T TELL YET"
        need          tries each that would catch a change of `margin` (only for CAN'T TELL YET,
                      and only when plan is True)
        need_from, need_to   the two rates that plan is for
        can_ever      False when these tests are too small to clear the bar whatever happens

    Matched tries use the exact McNemar test (only setups where the versions disagree count).
    Unmatched tries use Fisher's exact test. NO REAL CHANGE needs the whole range for the gap to
    sit inside plus or minus `margin`, so it is never said just because a small test saw no gap.
    """
    if not old or not new:
        raise ValueError("each version needs at least one try")
    if not 0 < margin < 1:
        raise ValueError("--margin must be between 0 and 1, e.g. 0.1 for 10 points")
    old_s, old_n = sum(1 for ok, _, _ in old if ok), len(old)
    new_s, new_n = sum(1 for ok, _, _ in new if ok), len(new)
    bar = look_bar(confidence, look)
    pairs, lined_up = match_tries(old, new)
    only_old = only_new = None
    if pairs is not None:
        only_old = sum(1 for a, b in pairs if a and not b)
        only_new = sum(1 for a, b in pairs if b and not a)
        p = matched_luck(only_old, only_new)
        can_ever = 2 / 2 ** len(pairs) < bar
        new_ahead = only_new > only_old
    else:
        p = fisher_two_sided(new_s, new_n, old_s, old_n)
        can_ever = smallest_p(new_n, old_n) < bar  # one version always working, the other never
        new_ahead = new_s / new_n > old_s / old_n
    gap = gap_range(new_s, new_n, old_s, old_n, 1 - bar)
    facts = {
        "old": (old_s, old_n), "new": (new_s, new_n), "pairs": pairs, "lined_up": lined_up,
        "only_old": only_old, "only_new": only_new, "p": p, "bar": bar, "look": look, "gap": gap,
        "margin": margin, "need": None, "need_from": None, "need_to": None, "can_ever": can_ever,
    }
    if p < bar:
        facts["verdict"] = "BETTER" if new_ahead else "WORSE"
    elif -margin < gap[1] and gap[2] < margin:
        facts["verdict"] = "NO REAL CHANGE"
    else:
        facts["verdict"] = "CAN'T TELL YET"
        start = min(max(old_s / old_n, 0.01), 0.99)
        end = start - margin if start - margin >= 0.01 else start + margin
        end = min(max(end, 0.01), 0.99)
        if end != start:
            facts["need_from"], facts["need_to"] = start, end
            if plan:  # the slow part, so a caller that only wants the verdict can skip it
                # they would be adding tries and looking again, so plan for the next look's stricter bar
                facts["need"] = tries_to_compare(start, end, 1 - look_bar(confidence, look + 1))[0]
    return facts


def read_tries(path, brain=None, match=None):
    """
    Read one version's test for the history. Takes the same CSV as `report`, a JSON-lines file
    (one object per try, its keys read like CSV columns), or a lerobot-eval folder. Returns (tries, matched_by, brain): tries is a list of [success, key, reason] in file
    order, where key names the setup a try ran on (so two versions can be matched one to one) or
    is None, and matched_by says in words what the key was built from ("" when there is none).

    `match` is a list of column names to build the key from, e.g. ["dot", "angle"]. Left out, the
    first of seed / episode / placement / setup / scene / case / spot / position / start / location
    that the file has is used. lerobot-eval runs are keyed by task and seed.
    """
    if os.path.isdir(path) or path.lower().endswith(".json"):
        if match:
            raise ValueError("--match is for CSV files. lerobot-eval runs are matched by task and seed.")
        episodes, _ = read_lerobot(path)
        seeded = all(isinstance(seed, (int, str)) and not isinstance(seed, bool) for _, _, _, seed in episodes)
        tries = [[ok, f"{task} / seed {seed}" if seeded else None, ""] for task, ok, _, seed in episodes]
        name = os.path.basename(os.path.abspath(os.path.dirname(find_eval_info(path)) or "."))
        return tries, "task and seed" if seeded else "", name
    rows, columns = read_rows(path)
    brains = sorted({r["brain"] for r in rows})
    if brain:
        if brain not in brains:
            raise ValueError(f"no brain called '{brain}' in {path}. It has: {', '.join(brains)}")
    elif len(brains) == 1:
        brain = brains[0]
    else:
        raise ValueError(f"{path} has {len(brains)} brains ({', '.join(brains)}). A version is one of them: add --brain NAME")
    rows = [r for r in rows if r["brain"] == brain]
    if match:
        cols = [c.strip().lower() for c in match if c.strip()]
        for c in cols:
            if c not in columns:
                raise ValueError(f"--match {c}: {path} has no column called {c}")
    else:
        cols = [c for c in MATCH_COLS if c in columns][:1]
    keyed = bool(cols) and all(all(r["cells"].get(c, "") != "" for c in cols) for r in rows)
    tries = [[r["ok"], " / ".join(r["cells"][c] for c in cols) if keyed else None, r["reason"]] for r in rows]
    if match and not keyed:
        raise ValueError(f"--match {', '.join(cols)}: some rows of {path} have that cell empty, so tries can't be matched")
    return tries, ", ".join(cols) if keyed else "", brain


def load_history(path):
    """The history file as a dict with "versions" and "checks". A file that is not there yet is an empty history."""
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
    """Write the history, whole or not at all: a crash half way through must not leave a broken file."""
    history["made_by"] = f"howsure {VERSION}"
    lines = ["{", f' "made_by": {json.dumps(history["made_by"])},', ' "versions": [']
    for i, version in enumerate(history["versions"]):  # one try per line would run to thousands of lines, so each list stays on one
        body = ", ".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in version.items())
        lines.append("  {" + body + "}" + ("," if i + 1 < len(history["versions"]) else ""))
    lines += [" ],", ' "checks": [']
    for i, check in enumerate(history["checks"]):
        lines.append("  " + json.dumps(check) + ("," if i + 1 < len(history["checks"]) else ""))
    lines += [" ]", "}"]
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(temp, path)


def find_version(history, name):
    for version in history["versions"]:
        if version["name"] == name:
            return version
    return None


def tries_fingerprint(*tests):
    """Twelve characters that change whenever any try in these tests changes. Used to tell a new look from a repeat."""
    text = json.dumps([[[bool(ok), key] for ok, key, _ in tries] for tries in tests], sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def count_of(tries):
    return sum(1 for ok, _, _ in tries if ok), len(tries)


def cmd_log(args):
    history = load_history(args.history)
    tries, matched_by, brain = read_tries(args.file, args.brain, parse_list(args.match) if args.match else None)
    name = (args.name or "").strip()
    if not name:
        stem = os.path.splitext(os.path.basename(os.path.abspath(args.file)))[0]
        name = brain if brain and brain != "all" else stem
    s, n = count_of(tries)
    lo, hi = success_range(s, n, args.confidence)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = {
        "name": name, "logged": now, "file": os.path.basename(os.path.abspath(args.file)),  # no folders: they can hold a name
        "fingerprint": file_fingerprint(args.file), "matched_by": matched_by,
        "tries": [[1 if ok else 0, key, reason] for ok, key, reason in tries],
    }
    old = find_version(history, name)
    if old is not None:
        if tries_fingerprint(old["tries"]) == tries_fingerprint(entry["tries"]):
            print(f"{name} is already in {args.history} with these same {n} tries. Nothing changed.")
            return
        if not args.update:
            raise ValueError(f"{name} is already in {args.history} with {len(old['tries'])} tries. To add tries to that version, "
                             f"log the bigger file again with --update. For a new version, pick a new --name.")
        was = len(old["tries"])
        entry["first_logged"] = old.get("first_logged", old["logged"])
        old.clear()
        old.update(entry)
        print(f"Updated {name}: {s} of {n} = {pct(s / n)}  (probably {pct(lo)} to {pct(hi)}). It had {was} tries before.")
    else:
        history["versions"].append(entry)
        print(f"Logged {name}: {s} of {n} = {pct(s / n)}  (probably {pct(lo)} to {pct(hi)})")
    save_history(args.history, history)
    if matched_by:
        print(f"Each try is tagged with its {matched_by}, so a later version run on the same ones is compared try by try.")
    else:
        print("No seed, placement or spot column found, so tries can't be matched with another version's. "
              "(Add one, or name yours with --match, and the check gets sharper.)")
    count = len(history["versions"])
    if count == 1:
        print(f"This is the first version in {args.history}. Log the next one, then run: {run_as()} check")
    else:
        print(f"{count} versions in {args.history}. To compare this one with the one before: {run_as()} check")


def cmd_check(args):
    conf = args.confidence
    history = load_history(args.history)
    versions = history["versions"]
    if not versions:
        raise ValueError(f"no versions in {args.history} yet. Log a test first: {run_as()} log results.csv --name v1")
    if args.new:
        new = find_version(history, args.new)
        if new is None:
            raise ValueError(f"no version called '{args.new}' in {args.history}. It has: {', '.join(v['name'] for v in versions)}")
    else:
        new = versions[-1]
    if args.against:
        old = find_version(history, args.against)
        if old is None:
            raise ValueError(f"no version called '{args.against}' in {args.history}. It has: {', '.join(v['name'] for v in versions)}")
    else:
        before = versions[:versions.index(new)]
        if not before:
            raise ValueError(f"{new['name']} is the first version in {args.history}, so there is nothing to check it against. "
                             f"Log another version, or name one with --against")
        old = before[-1]
    if old is new:
        raise ValueError("a version can't be checked against itself")

    pair = sorted([old["name"], new["name"]])
    state = tries_fingerprint(old["tries"], new["tries"])
    seen = []
    for c in history["checks"]:
        if c.get("pair") == pair and c.get("state") not in seen:
            seen.append(c.get("state"))
    look = seen.index(state) + 1 if state in seen else len(seen) + 1
    facts = check_facts(old["tries"], new["tries"], conf, args.margin, look)

    (old_s, old_n), (new_s, new_n) = facts["old"], facts["new"]
    width = max(len(old["name"]), len(new["name"]))
    count_width = max(len(f"{old_s} of {old_n}"), len(f"{new_s} of {new_n}"))
    print(f"Checking {new['name']} against {old['name']}")
    print()
    for version, s, n, when in ((old, old_s, old_n, "before"), (new, new_s, new_n, "now")):
        lo, hi = success_range(s, n, conf)
        count = f"{s} of {n}"
        print(f"   {version['name']:<{width}}  {'(' + when + ')':<8}  {count:<{count_width}} = {pct(s / n):>6}   probably {pct(lo)} to {pct(hi)}")
    gap, lo, hi = facts["gap"]
    print(f"   Change: {points(gap)} percentage points  (probably {points(lo)} to {points(hi)})")
    print()
    bar, p = facts["bar"], facts["p"]
    same = f"{new['name']} were no different from {old['name']}"
    if facts["pairs"] is not None:
        pairs = facts["pairs"]
        both = sum(1 for a, b in pairs if a and b)
        neither = sum(1 for a, b in pairs if not a and not b)
        by = new.get("matched_by") or "setup"
        print(f"   Both versions ran the same {len(pairs)} tries (matched by {by}), so each try is compared with its twin.")
        print(f"   Both worked: {both}    Both failed: {neither}    Only {old['name']} worked: {facts['only_old']}    Only {new['name']} worked: {facts['only_new']}")
        print(f"   {gap_line(p, bar, same)}  (matched tries)")
    else:
        if facts["lined_up"]:
            print(f"   Only {facts['lined_up']} tries share a setup, so they can't be matched one to one. Every try is treated as independent.")
        else:
            print("   The two tests can't be matched try by try, so every try is treated as independent.")
        print(f"   {gap_line(p, bar, same)}")
    if look > 1:
        print(f"   This is look {look} at these two versions, so the bar is stricter: p has to be under {bar:g}, not {look_bar(conf, 1):g}.")
        print("   (Each extra look is one more chance for luck to look like a real change.)")
    else:
        print(f"   To count as a real change, p has to be under {bar:g}.")
    print()
    verdict = facts["verdict"]
    if verdict == "WORSE":
        print(f"Verdict: WORSE. {new['name']} is worse than {old['name']}.")
    elif verdict == "BETTER":
        print(f"Verdict: BETTER. {new['name']} is better than {old['name']}.")
    elif verdict == "NO REAL CHANGE":
        print(f"Verdict: NO REAL CHANGE. If {new['name']} differs from {old['name']} at all, it is probably by less than {pct(args.margin)[:-1]} points.")
    else:
        print(f"Verdict: CAN'T TELL YET. A gap this size could be luck, and a real {pct(args.margin)[:-1]}-point change could be hiding in it.")
        if not facts["can_ever"]:
            print("   These tests are too small to show a real change even if one version always worked and the other never did.")
        if facts["need"]:
            way = "drop" if facts["need_to"] < facts["need_from"] else "rise"
            print(f"   To catch a {pct(args.margin)[:-1]}-point {way} from {pct(facts['need_from'])}, plan about {facts['need']:,} tries of each version "
                  f"(you have {old_n} and {new_n}).")
            print(f"   Add tries, log the bigger files with --update, and check again. Looking again is allowed: the bar gets stricter each time.")

    if state not in seen:
        history["checks"].append({
            "pair": pair, "new": new["name"], "old": old["name"], "state": state, "look": look,
            "when": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "tries": [old_n, new_n],
            "p": p, "bar": round(bar, 12), "verdict": verdict,
        })
        save_history(args.history, history)
    if verdict == "WORSE":
        sys.exit(1)  # so a training script can stop on a regression: `howsure check || echo "regression"`


# ---------- tasks: a test made of many different tasks, and which gaps between policies are clear ----------

TASK_COLS = ("task", "task_name", "task name")
POLICY_COLS = ("policy", "model", "method", "checkpoint", "name")
GROUP_COLS = ("group", "robot", "suite", "embodiment")
SUCC_COLS = ("successes", "success", "passed", "succeeded", "wins")
TRIES_COLS = ("tries", "trials", "rollouts", "episodes", "n")


def beta_inc(a, b, x):
    """The regularized incomplete beta function, by continued fraction. Only used for the t range below."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    if x > (a + 1) / (a + b + 2):  # the fraction converges faster from the other side
        return 1 - beta_inc(b, a, 1 - x)
    tiny = 1e-300
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    total = d
    for m in range(1, 500):
        for top in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)), -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + top * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + top / c
            c = c if abs(c) > tiny else tiny
            total *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return front * total / a


def t_cutoff(freedom, confidence=0.95):
    """How many standard errors wide a range must be when it is built from only a few numbers (Student's t)."""
    def two_tails(t):
        return beta_inc(freedom / 2, 0.5, freedom / (freedom + t * t))
    low, high = 0.0, 1e6
    for _ in range(200):
        mid = (low + high) / 2
        if two_tails(mid) > 1 - confidence:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def tasks_range(rates, confidence=0.95):
    """
    The range for a policy's success rate on tasks LIKE these, from one rate per task.
    Each task counts once, however many episodes it had, because episodes on one task are not separate evidence
    about other tasks. Returns (average, low, high).
    """
    n = len(rates)
    if n < 2:
        raise ValueError("need at least 2 tasks to say anything about tasks like these")
    average = sum(rates) / n
    spread = math.sqrt(sum((r - average) ** 2 for r in rates) / (n - 1))
    half = t_cutoff(n - 1, confidence) * spread / math.sqrt(n)
    return average, max(0.0, average - half), min(1.0, average + half)


def signflip_p(diffs):
    """
    Exact sign-flip test for a paired comparison across tasks. diffs holds, for each task, how many more
    successes policy A had than policy B (whole numbers). If the two were equally good on tasks like these,
    each task's difference was as likely to fall the other way, so we count every way of flipping the signs
    and see how often the total comes out at least this lopsided. With one try per task this is the exact
    McNemar test.
    """
    moved = [d for d in diffs if d != 0]
    if not moved:
        return 1.0
    observed = abs(sum(moved))
    ways = {0: 1}  # total -> number of sign choices that give it
    for d in moved:
        step = {}
        for total, count in ways.items():
            for new in (total + abs(d), total - abs(d)):
                step[new] = step.get(new, 0) + count
        ways = step
    return sum(count for total, count in ways.items() if abs(total) >= observed) / 2 ** len(moved)


def read_tasks(path):
    """A table with one row per task and policy: task, policy, successes, tries, and optionally a group such as the robot."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = table_reader(f)
        header = reader.fieldnames or []
        cols = {name: pick_column(header, options) for name, options in
                (("task", TASK_COLS), ("policy", POLICY_COLS), ("successes", SUCC_COLS), ("tries", TRIES_COLS), ("group", GROUP_COLS))}
        missing = [name for name in ("task", "policy", "successes", "tries") if not cols[name]]
        if missing:
            raise ValueError(f"{path}: no column for {', '.join(missing)}. Needed: task, policy, successes, tries (and optionally group or robot).")
        data, groups, order = {}, {}, []
        for line, row in enumerate(reader, start=2):
            task, policy = (row[cols["task"]] or "").strip(), (row[cols["policy"]] or "").strip()
            if not task and not policy:
                continue
            try:
                succ, tries = int(row[cols["successes"]]), int(row[cols["tries"]])
            except (TypeError, ValueError):
                raise ValueError(f"{path} line {line}: successes and tries must be whole numbers")
            if tries <= 0 or not 0 <= succ <= tries:
                raise ValueError(f"{path} line {line}: need 0 <= successes <= tries and tries > 0 (got {succ} of {tries})")
            if task in data.get(policy, {}):
                raise ValueError(f"{path} line {line}: {policy} already has a row for task {task!r}")
            data.setdefault(policy, {})[task] = (succ, tries)
            if task not in order:
                order.append(task)
            if cols["group"]:
                groups[task] = (row[cols["group"]] or "").strip()
    if not data:
        raise ValueError(f"{path}: no rows")
    return data, order, groups


def cmd_tasks(args):
    data, order, groups = read_tasks(args.file)
    alpha = 1 - args.confidence
    shared = [t for t in order if all(t in rows for rows in data.values())]
    if len(shared) < 2:
        raise ValueError("need at least 2 tasks that every policy ran")
    left_out = len(order) - len(shared)
    totals = {p: (sum(rows[t][0] for t in shared), sum(rows[t][1] for t in shared)) for p, rows in data.items()}
    ranked = sorted(data, key=lambda p: -sum(data[p][t][0] / data[p][t][1] for t in shared))
    once = all(data[p][t][1] == 1 for p in data for t in shared)
    width = max(len(p) for p in ranked)

    print(f"TASKS: {args.file}  ({len(shared)} tasks, {len(ranked)} {'policy' if len(ranked) == 1 else 'policies'}, {pct(args.confidence)} confidence)")
    if left_out:
        print(f"Note: {left_out} {'task was' if left_out == 1 else 'tasks were'} left out because not every policy ran {'it' if left_out == 1 else 'them'}.")
    print()
    print("1. Each policy")
    for p in ranked:
        succ, tries = totals[p]
        rates = [data[p][t][0] / data[p][t][1] for t in shared]
        lo, hi = success_range(succ, tries, args.confidence)
        average, t_lo, t_hi = tasks_range(rates, args.confidence)
        print(f"   {p:<{width}}  {succ} of {tries} = {pct(succ / tries)}")
        if once:
            print(f"   {'':<{width}}  probably {pct(lo)} to {pct(hi)}")
        else:
            print(f"   {'':<{width}}  on these exact tasks: {pct(lo)} to {pct(hi)}     on tasks like these: {pct(t_lo)} to {pct(t_hi)}")
    if once:
        print(f"   Every task was tried once, so the {len(shared)} tries are separate and one range covers both questions.")
    else:
        print("   'These exact tasks' pools every episode. 'Tasks like these' counts each task once, because episodes")
        print("   on one task are not separate evidence about other tasks. For a claim about new tasks, use the second.")

    if len(ranked) > 1:
        pairs = [(a, b) for i, a in enumerate(ranked) for b in ranked[i + 1:]] if args.all_pairs else list(zip(ranked, ranked[1:]))
        print()
        print(f"2. Which gaps are clear ({'every pair' if args.all_pairs else 'neighbours in the ranking'}, same tasks, task by task)")
        clear = 0
        for a, b in pairs:
            same_tries = all(data[a][t][1] == data[b][t][1] for t in shared)
            if same_tries:
                diffs = [data[a][t][0] - data[b][t][0] for t in shared]
            else:  # put each task on a common scale so the differences stay whole numbers
                diffs = [data[a][t][0] * data[b][t][1] - data[b][t][0] * data[a][t][1] for t in shared]
                scale = math.lcm(*[data[a][t][1] * data[b][t][1] for t in shared])
                diffs = [d * (scale // (data[a][t][1] * data[b][t][1])) for d, t in zip(diffs, shared)]
            p_tasks = signflip_p(diffs)
            wins, losses = sum(d > 0 for d in diffs), sum(d < 0 for d in diffs)
            ties = len(diffs) - wins - losses
            gap = sum(data[a][t][0] / data[a][t][1] - data[b][t][0] / data[b][t][1] for t in shared) / len(shared)
            verdict = "CLEAR" if p_tasks < alpha else "CAN'T TELL"
            clear += p_tasks < alpha
            print(f"   {a} vs {b}: {pct(abs(gap))[:-1]} points apart   {verdict}")
            print(f"      task by task: {a} ahead on {wins}, behind on {losses}, level on {ties}")
            print(f"      {gap_line(p_tasks, alpha, 'they were equally good on tasks like these')}")
            if not once:
                p_pooled = fisher_two_sided(*totals[a], *totals[b])
                flips = (p_pooled < alpha) != (p_tasks < alpha)
                print(f"      Pooling every episode instead gives {how_often(p_pooled, alpha)}. That only speaks for these exact tasks."
                      + (" It gives the other verdict here." if flips else ""))
        print(f"   {clear} of {len(pairs)} {'gap' if len(pairs) == 1 else 'gaps'} {'is' if clear == 1 or len(pairs) == 1 else 'are'} clear.")

    if groups and len(set(groups.values())) > 1:
        names = []
        for t in shared:
            if groups.get(t, "") not in names:
                names.append(groups.get(t, ""))
        print()
        print(f"{3 if len(ranked) > 1 else 2}. By group (successes of tries)")
        gwidth = max(len(g) for g in names + ["group"])
        cells = {g: [f"{sum(data[p][t][0] for t in shared if groups.get(t, '') == g)} of {sum(data[p][t][1] for t in shared if groups.get(t, '') == g)}"
                     for p in ranked] for g in names}
        widths = [max(len(p), *(len(cells[g][i]) for g in names)) for i, p in enumerate(ranked)]
        print(f"   {'group':<{gwidth}}  tasks  " + "  ".join(f"{p:>{w}}" for p, w in zip(ranked, widths)))
        for g in names:
            count = sum(groups.get(t, "") == g for t in shared)
            print(f"   {g:<{gwidth}}  {count:>5}  " + "  ".join(f"{c:>{w}}" for c, w in zip(cells[g], widths)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.replace("python howsure.py", run_as()), formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--confidence", type=float, default=0.95, help="default 0.95")
    parser.add_argument("--version", action="version", version=f"howsure {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    r = sub.add_parser("range", help="real success rate from successes and tries")
    r.add_argument("successes", type=int)
    r.add_argument("tries", type=int)
    r.set_defaults(func=cmd_range)

    n = sub.add_parser("need", help="tries needed to claim a success rate")
    n.add_argument("target", type=float, help="e.g. 0.95 for 95%%")
    n.add_argument("--failures", type=int, default=0, help="failures you allow (default 0)")
    n.set_defaults(func=cmd_need)

    c = sub.add_parser("compare", help="does model A beat model B, or could the gap be chance?")
    c.add_argument("a_succ", type=int)
    c.add_argument("a_tries", type=int)
    c.add_argument("b_succ", type=int)
    c.add_argument("b_tries", type=int)
    c.set_defaults(func=cmd_compare)

    cp = sub.add_parser("compare-plan", help="how many tries each before A and B can be told apart?")
    cp.add_argument("a_rate", type=float, help="your guess at A's true success rate, e.g. 0.8")
    cp.add_argument("b_rate", type=float, help="your guess at B's true success rate, e.g. 0.5")
    cp.add_argument("--chance", type=float, default=0.8, help="how often the test should find the gap (default 0.8)")
    cp.set_defaults(func=cmd_compare_plan)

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

    lb = sub.add_parser("lebox", help="read the results.jsonl a LeBox session writes (one policy, or compare two)")
    lb.add_argument("results", nargs="+", help="a LeBox output folder (holding results.jsonl), or the results.jsonl file")
    lb.add_argument("--target", type=float, help="also say which tasks are settled at this success rate, e.g. 0.9")
    lb.add_argument("--count-aborted", action="store_true", help="count aborted episodes as failures instead of leaving them out")
    lb.add_argument("--all-tasks", action="store_true", help="list every unsettled task instead of the first 5")
    lb.set_defaults(func=cmd_lebox)

    tk = sub.add_parser("tasks", help="a test made of many different tasks: honest ranges, and which gaps between policies are clear")
    tk.add_argument("file", help="CSV with one row per task and policy: task, policy, successes, tries (and optionally group or robot)")
    tk.add_argument("--all-pairs", action="store_true", help="compare every pair of policies instead of neighbours in the ranking")
    tk.set_defaults(func=cmd_tasks)

    sh = sub.add_parser("ship", help="one verdict: is this robot ready to ship? (YES, NOT YET or NO)")
    sh.add_argument("file", help="CSV with columns brain, success, reason (like report), or a lerobot-eval folder")
    sh.add_argument("--target", type=float, required=True, help="success rate it must reach, e.g. 0.9")
    sh.add_argument("--brain", help="which brain to judge, if the file has more than one")
    sh.add_argument("--rare", action="append", metavar="NAME[=LIMIT]",
                    help="a rare failure to put an upper bound on, e.g. collision. Add a limit to make it part of "
                         "the verdict: collision=0.02 means at most 2%% of tries. Can be given more than once.")
    sh.add_argument("--conditions", default="", help='what was tested, printed on the page, e.g. "SO-101, red cube, desk lamp"')
    sh.add_argument("--target-from", default="", metavar="WHO",
                    help='who set the target and why, printed on the page, e.g. "customer spec v2" or "our own call"')
    sh.add_argument("--out", default="ship_report.html", help="page to write (default ship_report.html; 'none' to skip)")
    sh.set_defaults(func=cmd_ship)

    te = sub.add_parser("test", help="walk through a real-robot test one try at a time, and stop when it is settled")
    te.add_argument("--target", type=float, required=True, help="success rate to prove, e.g. 0.9")
    te.add_argument("--file", default="test.csv", help="where the tries are saved (default test.csv; an existing file is carried on)")
    te.add_argument("--failures", type=int, default=0, help="failures the plan allows (default 0)")
    te.add_argument("--spots", default="training", help="training (T1-T9), between (I1-I4), outside (E1-E3), all, or a list like T1,T5,E2")
    te.add_argument("--brains", default="", help="names to test, comma separated (default: one robot)")
    te.add_argument("--seed", type=int, default=0, help="shuffle seed (default 0)")
    te.add_argument("--keep-going", action="store_true", help="run every planned try even after the answer is settled")
    te.set_defaults(func=cmd_test)

    lg = sub.add_parser("log", help="save one version's test into the history, to check later versions against")
    lg.add_argument("file", help="CSV with columns brain, success, reason (like report), a JSON-lines file with the same keys, or a lerobot-eval folder")
    lg.add_argument("--name", help="what to call this version, e.g. v2 or step_40000 (default: the brain's or the file's name)")
    lg.add_argument("--brain", help="which brain to log, if the file has more than one")
    lg.add_argument("--match", metavar="COLUMN[,COLUMN]",
                    help="column(s) naming the setup each try ran on, e.g. seed or dot,angle. Versions run on the same "
                         "setups are then compared try by try (default: seed, episode, placement, setup, scene, case or spot if present)")
    lg.add_argument("--update", action="store_true", help="this name is already logged: replace its tries with this bigger file")
    lg.add_argument("--history", default=HISTORY_FILE, help=f"history file (default {HISTORY_FILE} in this folder)")
    lg.set_defaults(func=cmd_log)

    ck = sub.add_parser("check", help="is the newest version worse, better or the same as the one before? (exit code 1 if WORSE)")
    ck.add_argument("--new", metavar="NAME", help="version to check (default: the last one logged)")
    ck.add_argument("--against", metavar="NAME", help="version to check it against (default: the one logged before it)")
    ck.add_argument("--margin", type=float, default=0.1, help="smallest change you care about, as a share (default 0.1 = 10 points)")
    ck.add_argument("--history", default=HISTORY_FILE, help=f"history file (default {HISTORY_FILE} in this folder)")
    ck.set_defaults(func=cmd_check)

    args = parser.parse_args()
    if not 0 < args.confidence < 1:
        hint = f" Did you mean {args.confidence / 100:g}?" if 1 < args.confidence < 100 else ""
        parser.error(f"--confidence must be between 0 and 1, e.g. 0.95 for 95%.{hint}")
    try:
        args.func(args)
    except (ValueError, OSError) as e:
        # just the sentence that says what went wrong, not a long traceback or the whole usage list
        print(f"howsure: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
