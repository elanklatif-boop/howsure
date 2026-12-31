# howsure

**How sure can you be about a robot test result?**

10 out of 10 doesn't prove 100%:

```
$ pip install howsure
$ howsure range 10 10
10 of 10 = 100% measured
The real success rate is probably between 72.2% and 100% (95% confidence)
No failures seen. That only proves the failure rate is probably below 27.8%.
```

One Python file, no dependencies. It works for anything that passes or fails, not only robots.

![One published robot model rerun five times: 59, 50, 55 and 58 of 100 and 318 of 500, against a published 65.4%](https://howsure.dev/five-runs.png)

I reran one published model five times. All five came in under its published score. [The plans and the results](https://howsure.dev/replications/).

**Try it in your browser, nothing to install: [howsure.dev/tool](https://howsure.dev/tool/)**

**See 88 published robot results with their ranges: [howsure.dev/results](https://howsure.dev/results/)**

**Plan a test before you run it, and file the plan publicly: [howsure.dev/plan](https://howsure.dev/plan/)**

**Rerun a published result in 10 minutes on a free Colab, no robot needed: [howsure.dev/replications](https://howsure.dev/replications/)** [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/elanklatif-boop/howsure/blob/main/notebooks/replicate.ipynb)

"My robot succeeded 17 of 20 times" sounds like 85%. With only 20 tries, the real rate could be anywhere from 64% to 95%. howsure tells you that range, how many tries you need before you can make a claim, whether one robot brain (policy) beats another or the gap could just be chance, and why your robot fails. It reads `lerobot-eval` results directly, walks you through a test on a real arm, and gives one verdict on whether the robot is ready: YES, NOT YET or NO.

One Python file. No packages to install.

![Success rates with 95% ranges for 7 robot policies on 255 real SO-101 stacking runs](https://howsure.dev/success_ranges.png)

## Get started

With pip (Python 3.8 or newer):

```
pip install howsure
howsure range 17 20
```

After a pip install, type `howsure` wherever this page says `python howsure.py`.

Or with nothing installed but Python:

1. Install Python 3.8 or newer from [python.org](https://www.python.org/downloads/) (most Macs and Linux machines already have it).
2. Click the green **Code** button at the top of this page, then **Download ZIP**, and unzip it. Or: `git clone https://github.com/elanklatif-boop/howsure`
3. Open a terminal in the folder and run:
   ```
   python howsure.py range 17 20
   ```

On Windows, if `python` isn't found, try `py howsure.py range 17 20` instead.

## Example: 255 real SO-101 runs

This is the report on 255 real block-stacking runs from Adam de Bloois's [ArmnetBench failure atlas](https://huggingface.co/datasets/axiomrobotics/armnetbench-failure-atlas):

```
1. Success rate per brain
   pi0.5        13 of 30   =  43.3%   probably 27.4% to 60.8%
   pi0          10 of 30   =  33.3%   probably 19.2% to 51.2%
   grootn1.7     8 of 30   =  26.7%   probably 14.2% to 44.4%
   smolvla       3 of 45   =   6.7%   probably 2.3% to 17.9%
   molmoact2     3 of 60   =     5%   probably 1.7% to 13.7%
   diffusion     0 of 30   =     0%   probably 0% to 11.4%
   act           0 of 30   =     0%   probably 0% to 11.4%

2. Is the top brain really the best?  pi0.5 vs pi0
   If they were equally good, a gap this big would still show up 59.6% of the time (p = 0.596).
   Verdict: not sure yet. pi0.5 and pi0 could be equally good. Run more tries.

3. Why it failed  (218 failed tries)
   missed_grasp          160  =  73.4% of failures   probably 67.2% to 78.8%
   near_miss              36  =  16.5% of failures   probably 12.2% to 22%
   ...
```

pi0.5 tops the table, but with 30 tries each there is no evidence it beats pi0: if the two were equally good, a gap this big or bigger would still turn up about 60% of the time. That is what p = 0.596 means. It is not the chance that the gap is luck. Under 0.05 is when you can call a winner. These two were picked because they came top, so treat the comparison as a first look, not a test planned in advance. And 0 of 30 does not mean "never": the real rate could still be as high as 11.4%.

Success is ArmnetBench's own verdict for each run. The failure reasons come from Adam's AI labeler.

## The thirteen commands

**range**: what is the real success rate?
```
python howsure.py range 17 20
17 of 20 = 85% measured
The real success rate is probably between 64% and 94.8% (95% confidence)
```

**need**: how many tries before I can claim a success rate?
```
python howsure.py need 0.95
To claim at least 95% success (95% confidence),
you need 59 tries with no failures.

python howsure.py need 0.95 --failures 1
you need 93 tries with at most 1 failure(s).
```

**compare**: does brain A beat brain B, or could the gap be chance?
```
python howsure.py compare 16 20 8 20
Gap: A minus B = +40 points  (probably +9.6 to +61.7)
If A and B were equally good, a gap this big would still show up 2.2% of the time (p = 0.022).
Verdict: A is better. Equally good brains would show a gap this big less than 5% of the time.
```

The gap line says how big the difference is, which the verdict alone does not: with thousands of tries even a 2 point gap comes out as "A is better", and you decide whether 2 points matters.

**compare-plan**: how many tries each, before you compare two brains?
```
python howsure.py compare-plan 0.8 0.5
To tell 80% from 50% (95% confidence),
you need about 44 tries each (88 in all) to find the gap about 80% of the time.

Tries each   Chance the test finds the gap
        10   about 13%
        20   about 41%
        40   about 75%
        44   about 80%

These are the tries you need if your guesses at the two rates are right. A smaller real gap needs more.
If both brains can run the very same episodes (same seeds), matching them can settle it with fewer.
```
You give your guess at each brain's true success rate. It counts how often Fisher's exact test would find that gap at each number of tries, and gives the fewest that reaches 80% (change that with `--chance`). The lesson is in the table: 20 tries each finds a gap as big as 80% against 50% less than half the time, so most small comparisons end in "not sure yet" even when one brain really is better. Up to 400 tries each the count is exact; above that it uses the textbook formula.

**report**: the whole picture from a file of test runs.
```
python howsure.py report runs.csv
```
The file has one row per try:

| brain | success | reason |
|---|---|---|
| pi0 | 1 | |
| pi0 | 0 | missed_grasp |
| act | 0 | dropped |

`success` is 1 or 0. `reason` is why it failed and can be left blank. Column names `policy`/`model`, `result`/`outcome` and `first_failure` also work.

If more than one thing went wrong in a try, list them with `;` between them, like `missed_grasp; dropped`. Each one is counted, so the shares can add up to more than 100%, and the report says so when they do.

With 20 or more tries for a brain, the report also checks for drift: did the success rate change between the first half of the test and the second? It reads the tries in the order of a `run` column if the file has one, otherwise in row order.

To run the report on the failure atlas yourself, use `get_atlas.py`, the helper script in this repo next to `howsure.py`. It downloads the atlas and turns it into a file the report can read:
```
python get_atlas.py
python howsure.py report atlas_runs.csv
```

**plan**: make a test checklist before you start.
```
python howsure.py plan --target 0.9 --out plan.csv
```
It works out how many tries you need to back up the target, spreads them evenly across the spots on your test area, and shuffles the order so easy and hard spots don't bunch together. You get a CSV with one row per try and empty `success` and `reason` columns to fill in as you go. The default spots are `T1` to `T9`; use `--spots all`, `--spots outside`, or your own list like `--spots A,B,C`. Use `--brains act,smolvla` to test several in one mixed-up order.

When it's filled in:
```
python howsure.py report plan.csv --target 0.9
```
The report then also shows success by spot, and a clear YES / NOT YET / NO on whether you can claim the target. YES means the results back it up. NO means the robot is clearly below it. NOT YET means there are too few tries to say either way, and it tells you the shortest new test that could settle it. It does not tell you to keep adding tries until it says YES: in simulation, for a robot sitting exactly on a 90% target, that turned a 5% chance of a lucky YES into about 13%. A plan only gives its verdict once every planned try is run.

`plan` also prints how hard the plan is to pass. The shortest plan (no failures allowed) is the cheapest to run but easy to fail by bad luck: a robot that truly succeeds 95% of the time passes a 36-try, no-failure plan for 90% only about 16% of the time. `--failures 2` gives a longer plan that a good robot passes more often.

**scores**: when each try has a number instead of pass/fail (reward, distance, time).
```
python howsure.py scores example_scores.csv
SCORES: example_scores.csv  (60 tries, 95% confidence, higher is better)

1. Average score per brain
   A    20 tries  average    11.77   probably 10.18 to 13.43
   B    20 tries  average      8.5   probably 6.74 to 10.16
   C    20 tries  average      4.8   probably 3.31 to 6.34

2. Is the top brain really the best?  A vs B
   Gap in averages: 3.27  (probably 0.92 to 5.68)
   If they were equally good, a gap in averages this big would still show up 1.1% of the time (p = 0.011).
   Verdict: A is better than B.
```
`example_scores.csv` is made-up data to show the output. The file has columns `brain` and `score` (`reward`, `return`, `value`, `distance` and `time` also work). Add `--lower-is-better` for things like time or error.

**lerobot**: read `lerobot-eval` results directly, with no CSV. Walkthrough with real output: [howsure.dev/lerobot](https://howsure.dev/lerobot/).
```
python howsure.py lerobot outputs/eval/my_run
```
Point it at the folder `lerobot-eval` wrote (its `--output_dir`, the one holding `eval_info.json`). You get the overall range, a table of success per task, and with `--target 0.9` the same YES / NOT YET / NO answer as the report. If the tasks clearly differ, it says so: then the overall range only describes that mix of tasks, not a task you haven't tested.

Give it two folders to check one checkpoint against another:
```
python howsure.py lerobot example_lerobot/checkpoint_new example_lerobot/checkpoint_old
LEROBOT EVAL: checkpoint_new vs checkpoint_old  (2 runs, 180 episodes, 95% confidence)

1. Overall success per run
   checkpoint_new    68 of 90   =  75.6%   probably 65.8% to 83.3%
   checkpoint_old    60 of 90   =  66.7%   probably 56.4% to 75.5%

2. Is the top run really the best?  checkpoint_new vs checkpoint_old
   Both runs used the same 90 seeds, so each episode is compared with its twin.
   Both succeeded: 58    Both failed: 20
   Only checkpoint_new succeeded: 10    Only checkpoint_old succeeded: 2
   If they were equally good, a gap this big would still show up 3.9% of the time (p = 0.039).  (matched episodes)
   Ignoring the matching, p would be 0.250.
   Verdict: checkpoint_new is better than checkpoint_old.

3. Where they differ  (3 tasks, biggest gaps first)
   task        checkpoint_new  checkpoint_old  gap
   tabletop_2  23 of 30        18 of 30        +17 points   push the cube to the marked square
   tabletop_1  17 of 30        15 of 30        +7 points   stack the blue cube on the red cube
   tabletop_0  28 of 30        27 of 30        +3 points   pick up the red cube and put it in the bowl
```
The `example_lerobot` runs are made-up data to show the output. When both runs used the same seeds, every episode has a twin that started the same way, so howsure compares them one to one. That is a sharper test: in this example, treating the runs as unrelated gives 0.250 (could be luck), and matching them gives 0.039. `lerobot-eval` starts from seed 1000 unless you change it, so two runs with default settings are already matched. If you set `--seed`, use the same one for both checkpoints.

Matching by seed is for simulated runs, where the same seed really does give the same start. On a real arm no two tries start exactly alike, and conditions drift during a session (lighting, heat, wear). So when you compare A and B on a real arm, mix the order instead of running all of one first. The `plan` command shuffles the order for you.

If a results file has no seed for each episode, howsure still works, with the plain unmatched comparison.

**lebox**: read the results a [LeBox](https://github.com/fysical-ai/lebox) test bench writes.
```
python howsure.py lebox runs/1
python howsure.py lebox runs/act runs/smolvla --target 0.9
```
LeBox resets its own modules and scores every episode from the encoders, then saves one line per episode in `results.jsonl`. Point howsure at that folder (or the file). LeBox already prints success rates with a range, so howsure adds what it doesn't:

- **A vs B on the same starts.** Two policies run through the same suite and seed start each episode from the same planned position, so each episode is compared with its twin (exact McNemar test).
- **Why episodes failed**, using LeBox's own outcome labels (`no_contact`, `overshoot`, `late`, ...), each with a range.
- **How far episodes got** on tasks with more than one step: for each step, how many of the episodes that reached it got through it, so a weak late step isn't hidden by early failures.
- **Did the robot change during the session?** A LeBox suite runs its tasks in the same order every time, so a plain first-half / second-half split would mix up "the servos warmed up" with "the hard tasks come last". howsure pairs each task's early episodes with its own late ones instead.
- **Can you stop?** With `--target`, each task is marked settled YES, settled NO, or keep going (with how many more successes in a row would settle it). The rule is built for checking after every episode.

Aborted episodes (stopped from outside, not scored) are left out; add `--count-aborted` to count them as failures. LeBox's own report counts them, so its totals can differ.

**tasks**: a test made of many different tasks. Honest ranges, and which gaps between policies are clear.
```
python howsure.py tasks example_tasks.csv
python howsure.py tasks results.csv --all-pairs
```
The file has one row per task and policy: `task, policy, successes, tries`, and optionally `group` or `robot`. howsure prints:

- **Two ranges for each policy** when tasks were repeated. "On these exact tasks" pools every episode. "On tasks like these" counts each task once, because episodes on one task are not separate evidence about other tasks. Why that matters: [howsure.dev/tasks-not-tries](https://howsure.dev/tasks-not-tries/).
- **Which gaps are clear**, task by task. Every policy is compared with the next one in the ranking on the same tasks, with CLEAR or CAN'T TELL, and it says when pooling the episodes would have given the other verdict.
- **Successes by group**, so you can see when a lead comes from one robot or one suite.

If every task was tried once, the tries are separate and one range covers both questions.

No install: paste the same table at [howsure.dev/tasks](https://howsure.dev/tasks/) and it runs in your browser.

**ship**: is this robot ready? One verdict, on one page.
```
python howsure.py ship example_ship.csv --target 0.9 --target-from "made-up example" --rare collision=5%
SHIP REPORT: example_ship.csv  (act_v3, 60 tries, 95% confidence)

Verdict: NOT YET
Target:  at least 90% success
Set by:  made-up example
Why:     The true success rate is at least 89.8% and at most 99.5% (each with 95% confidence). The 90% target sits between the two, so these tests can't say yes or no yet.

1. Success
   Measured:  58 of 60 = 96.7%
   At least:  89.8%   (the unlucky case)
   At most:   99.5%   (the lucky case)
   Drift:     No sign the robot changed during the test (first half 29 of 30, second half 29 of 30).

2. What would settle it
   Success target: Don't add tries to this test until it says YES: that makes a lucky YES too likely. Run a new, planned test instead.
   Success target: Fewest tries: a new test of 29 tries with no failures. A robot truly at the measured 96.7% would pass that about 37% of the time.
   Success target: For a better chance, allow failures: 89 tries with at most 4 failure(s) would pass about 82% of the time at that rate.
   collision limit: A new test of 59 tries with no collision would back up this limit.

3. Rare failures
   collision: 1 of 60 tries = 1.7%   could be as high as 7.7%   limit 5%: NOT YET
   ...
```
58 of 60 looks like an easy pass, but the unlucky case is 89.8%, just under the target. One more clean try would tip it to YES, and that is exactly why the report does not say so: adding tries until the answer flips makes a lucky YES too likely. It gives the shortest new test instead, and your chance of passing it. `example_ship.csv` is made-up data to show the output, and so is the 90% target: nobody asked for it. With an 85% target the same results say YES. The verdict is only as meaningful as the target, so say where yours came from.

It also writes `ship_report.html`, one page you can open in a browser, print or hand to someone:

![One-page ship report: verdict NOT YET, measured 96.7%, true rate at least 89.8% and at most 99.5%, against a 90% target](https://howsure.dev/ship_report.png)

- It takes the same file as `report`, or a `lerobot-eval` folder. If the file has several brains, pick one with `--brain NAME`.
- `--rare collision` puts an upper limit on how often a rare failure could really happen, even if you saw it once or never. `--rare collision=5%` (or `collision=0.05`) makes "at most 5% of tries" part of the verdict. For a true count, give the file a `collision` column with 1 or 0 for every try. Without one, howsure counts from the failure reasons, which only catch it when someone wrote it down for a failed try. That can undercount, so a limit counted this way can come out NO or NOT YET but never YES: missing records are not proof it didn't happen.
- **A plan stopped part-way.** If the file is a checklist from `plan` or `test` with tries still blank, the ordinary verdict does not apply, because stopping when the results look good is the same trap as adding tries until they do. The report then uses the stopping rule that `test` uses, says how much of the plan was run, and gives NOT YET unless that rule had settled.
- **Drift.** If the success rate was clearly different in the second half of the test than in the first, the report says "Heads up" next to the verdict. The verdict itself does not change, but something about the robot or the setup probably did, so find out what before you trust it.
- **Audit line.** The bottom of the page names the howsure version, when the page was made, the data file with the start of its SHA-256 fingerprint, and the command to run again. Anyone holding the same file can check that the page really came from it: change one cell and the fingerprint changes.
- `--target-from "customer spec v2"` prints who set the target, and why if you add it, next to the verdict. A YES against a number a customer wrote down means something different from a YES against a round number you picked. Leave it out and the page says "Target set by: not recorded", and adds a line that a reader can't tell what the verdict covers.
- `--conditions "SO-101, red cube, desk lamp"` prints what you tested on the page. The verdict only covers those conditions. It is evidence about reliability, not a safety certification.

**test**: walk through a test on a real arm, one try at a time.
```
python howsure.py test --target 0.9
New test: 36 tries to prove at least 90% success (95% confidence).
Pass rule: at most 0 failure(s) in 36 tries.
A robot better than the target can still fail this plan: one that truly succeeds 95% of the time passes it about 16% of the time. Allowing more failures (--failures) gives a longer test that is easier to pass.
Saved as test.csv. You can quit any time and carry on later with the same command.
For each try: y = it worked, n = it failed, u = undo the last one, q = quit.

Try 1 of 36: put the object on T1. Did it work? [y/n/u/q] y
   1 of 1 so far = 100%   (not settled yet)
Try 2 of 36: put the object on T5. Did it work? [y/n/u/q] n
   What went wrong? More than one thing: put ; between them, first one first (like 1;3).
   1 missed_grasp   2 near_miss   3 dropped   4 wrong_place   5 stuck_or_timeout   6 collision   7 other
   Number, or type your own (Enter to skip): 3
```
It makes the same shuffled plan as `plan`, saves after every try, and tells you when you can stop because the answer is already settled. A robot that keeps failing is caught in about ten tries instead of the whole plan. When you finish or stop, run `ship` on the file for the verdict page. The options are the same as `plan` (`--spots`, `--brains`, `--failures`), and `--file` picks where the tries are saved.

**log** and **check**: did the new version get worse?

Log each version's test once, then `check` compares the newest version with the one before:
```
python howsure.py log v1.csv --name v1
Logged v1: 35 of 40 = 87.5%  (probably 73.9% to 94.5%)

python howsure.py log v2.csv --name v2
Logged v2: 22 of 40 = 55%  (probably 39.8% to 69.3%)

python howsure.py check
Checking v2 against v1

   v1  (before)  35 of 40 =  87.5%   probably 73.9% to 94.5%
   v2  (now)     22 of 40 =    55%   probably 39.8% to 69.3%
   Change: -32.5 percentage points  (probably -49.9 to -11.8)

   Both versions ran the same 40 tries (matched by seed), so each try is compared with its twin.
   Both worked: 19    Both failed: 2    Only v1 worked: 16    Only v2 worked: 3
   If v2 were no different from v1, a gap this big would still show up 0.4% of the time (p = 0.004).  (matched tries)
   To count as a real change, p has to be under 0.04.

Verdict: WORSE. v2 is worse than v1.
```
"Probably" means a 95% range: the real success rate, or the real change, is very likely inside it.

The verdict is one of four:
- **WORSE** or **BETTER**: the change is too big to be luck.
- **NO REAL CHANGE**: the whole likely range of the change sits within 10 points either way (set this with `--margin`), so whatever changed is too small to matter. A small test that just saw no gap gets CAN'T TELL YET instead.
- **CAN'T TELL YET**: the range is still too wide to say. Run more tries and check again.

`check` exits with code 1 on WORSE, so it can stop a build or a training script. The history lives in `howsure_history.json` in the same folder. `log` reads the same CSV as `report`, a JSON-lines file (one object per try, with the same keys, e.g. `{"seed": 7, "success": true}`; win and loss count too), or a `lerobot-eval` folder. If two versions ran on the same seeds, placements or spots, the tries are compared one to one, which needs fewer tries.

To add tries to a version you already logged, run `log` again on the bigger file with `--update`. Checking again after that is safe: the first check of a pair needs p under 0.04, and each later check of the same pair needs a smaller p (0.005, then 0.0025, and so on), so checking after every batch doesn't make a false WORSE more likely.

**In GitHub Actions**, one step logs the new results and checks them against the last version. The job fails on WORSE, and the verdict shows on the run's summary page:
```yaml
- uses: actions/cache@v4            # keeps the history between runs
  with:
    path: howsure_history.json
    key: howsure-${{ github.run_id }}
    restore-keys: howsure-
- uses: elanklatif-boop/howsure@v0.9.3
  with:
    results: eval/results.csv       # or a lerobot-eval output folder
    name: step_${{ github.run_number }}
```
Other inputs: `margin`, `match`, `update`, `fail-on-worse` (default true) and `history`. The step's `verdict` output is WORSE, BETTER, NO REAL CHANGE, CAN'T TELL YET, or FIRST when there's nothing to compare against yet. You can also commit `howsure_history.json` instead of caching it.

Add `--confidence 0.9` (or 0.99) before the command to change the confidence level. The default is 95%. `python howsure.py --version` prints the version.

Files saved with semicolons or tabs instead of commas work too (Excel does this in many countries), including scores written with a decimal comma like `0,85`.

## Failure reasons

Put the first thing that went wrong first. If something else went wrong in the same try, add it after a `;` (for example `missed_grasp; collision`):

| Reason | Means |
|---|---|
| missed_grasp | Closed the claw and nothing came up |
| near_miss | Grabbing only: closed right at the edge of the object and only just missed |
| dropped | Lifted the object, then lost it before the target |
| wrong_place | Let go on purpose, but it landed next to the target or slid off |
| stuck_or_timeout | Repeats the same small motion or freezes for 10 s or more |
| collision | Hit something it should not have, including knocking off an object it had placed correctly |
| other | Anything else |

Check the wrist camera before choosing between missed_grasp and dropped. Thin objects like cables look like an empty claw on the gripper reading.

## How it works

- **range** uses the Wilson score interval, which stays sensible at 0 of n and n of n.
- **need** finds the smallest number of tries where seeing that few failures would be unlikely if the robot were only at the target rate. With no failures this is the "rule of three": about 3 / (1 − target).
- **compare** uses Fisher's exact test, which works for the small numbers robot tests produce. The size of the gap comes with Newcombe's range, built from the two Wilson ranges. Right at the edge the range and the verdict can disagree, because they are worked out in different ways; the verdict follows the exact test.
- **compare-plan** works out, for every pair of scores the two brains could get, whether **compare** would call the gap real, and adds up the chance of those pairs at the rates you guessed. It is checked against scipy's Fisher test tried on every outcome.
- **plan** and `report --target` use the same rule as **need**, so a plan's pass rule and the report's YES always agree.
- **lerobot** uses the same Wilson range that `lerobot-eval` itself now prints for a single run. For two runs with the same seeds it uses the exact McNemar test: only the episodes where the two runs disagree count, and each one is treated as a coin flip. Without shared seeds it falls back to Fisher's exact test.
- **lebox** uses the same Wilson range LeBox prints (checked against its own formula on every count up to 119 episodes). Policies are matched on the planned start (suite, level, group, task, episode number and seed). The drift check pairs the k-th episode of each task in the first half of the session with its k-th episode in the second half and uses the exact McNemar test, so a fixed task order can't fake a drift. The stop check is the same any-time rule as **test**, applied to each task on its own, because the tasks in a suite are not equally hard.
- **tasks** puts a t range across the per-task success rates for "tasks like these" (checked against scipy), and compares two policies with an exact sign-flip test on the per-task differences: every way of flipping which policy won each task is counted, with no sampling (checked against brute force; with one try per task it is the exact McNemar test). On made-up equally good policies it calls a gap clear less than 8% of the time at 95% confidence.
- **ship** uses exact one-sided bounds (Clopper-Pearson). YES means the lower bound clears the target, NO means the upper bound is under it, and NOT YET means the target sits in between. This is the same rule as **need**, so 59 clean tries is a YES for 95% and 58 is not. The bounds are a little wider than the Wilson range that **report** prints, because they are built never to promise too much. Each bound is one-sided at 95%, so the two together are a 90% range, and the report words them as "at least" and "at most" for that reason. The verdict is only fair for a number of tries fixed in advance, so NOT YET points to a new planned test, and a plan with blank tries is judged by the any-time rule below.
- **test** lets you check after every try, which the ordinary test does not allow: stop at the first YES and you get a lucky YES far too often (about 21% of the time for a robot sitting exactly on a 90% target, in simulation). The early stop uses a likelihood-ratio rule that stays valid however often you look (Ville's inequality), at a stricter 99% bar because the test can also end with the ordinary verdict at the end of the plan. The price is more tries: an early YES for 90% takes 62 clean tries, so in a normal plan the early stop mostly catches robots that are failing. The total chance of a wrong answer is at most 6% on paper and stayed under 5% in every simulated plan.
- **check** compares two logged versions with the exact McNemar test when their tries share seeds or setups, and Fisher's exact test when they don't. The gap comes with Newcombe's range. Each time the same pair is checked again with more tries, the bar gets stricter (at 95% confidence the 5% is shared out: 4% for the first look, then half of what is left each time, so 0.5%, 0.25% and so on), so checking after every batch can't wear the bar down. NO REAL CHANGE needs the whole range of the change to sit inside `--margin`.
- **The drift check** in `report` and `ship` splits a brain's tries into a first and a second half, in the order they were run, and compares the two with Fisher's exact test. In simulation a steady robot set it off under 5% of the time. It only catches a big change: a drop from 95% to 60% halfway through 60 tries was caught 89% of the time, a drop from 95% to 80% only 24% of the time, and a slow slide of 10 points across the whole test almost never (3%).
- **scores** gives a bootstrap range for each average and a permutation test for the gap, so it works for any shape of scores. Results repeat exactly (fixed seed, change it with `--seed`). With under 10 tries per brain the range comes out too narrow: in testing, a 95% range held the true average about 89% of the time at 10 tries, and 95% at 20.

## Status

- **Solid:** the maths. Every command is checked against scipy and statsmodels, and the example near the top of this page uses 255 real robot runs. The checks are in [`tests/`](tests) and you can run them yourself. The [online tool](https://howsure.dev/tool/) is a copy of this file written for the browser, and [`tests/browser/`](tests/browser) checks it against this file on over 130,000 cases.
- **Not proven yet:** howsure has not judged a robot I ran myself, and I don't know of anyone else using it so far. The `example_lerobot` and `example_ship.csv` data are made up, and `test` has only been tried with typed-in answers, not at a real arm.
- **Known limits:** every try is treated as the same coin flip, but a real arm drifts during a session (heat, wear, lighting). The drift check only catches a big, sudden change, not a slow slide. Failure reasons depend on who labels them, and that is not measured yet. And howsure can't tell you what the target should be: that comes from whoever needs the robot to work.
- **Next:** a first real test on an SO-101, and a way to measure how much two people's failure labels agree.

If you try it on your own results and something breaks or reads wrong, please open an issue.

## Data and thanks

- [ArmnetBench](https://armnet.dev) for publishing every real SO-101 run.
- [LeRobot](https://github.com/huggingface/lerobot), whose `lerobot-eval` saves each episode's result and seed, which is what makes the matched comparison possible.
- Simon Cowling for [LeBox](https://github.com/fysical-ai/lebox), a self-resetting, self-scoring test bench for the SO-101.
- Adam de Bloois for the [failure atlas](https://huggingface.co/datasets/axiomrobotics/armnetbench-failure-atlas). The failure reasons in the example come from his AI labeler.
