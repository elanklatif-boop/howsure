# Tests

These check howsure's numbers against scipy and statsmodels, and check that every command prints what it should.

```
pip install scipy statsmodels
python tests/run_all.py
```

It takes about five minutes. howsure itself needs no packages; scipy and statsmodels are only used here, as the independent answer to compare against.

| File | What it checks |
|---|---|
| `test_howsure.py` | `range`, `need`, `compare` and `report` against statsmodels and scipy |
| `test_scores.py` | bootstrap ranges and the permutation test, including how often the range really holds the true average |
| `test_plan.py` | test plans, and that a plan's pass rule matches the report's verdict |
| `test_edges.py` | odd inputs get a short message, never a crash or a nonsense number |
| `test_lerobot.py` | reading `lerobot-eval` results in all three layouts, matching by seed, exact McNemar against scipy and statsmodels |
| `test_lebox.py` | reading LeBox `results.jsonl`, matching on planned starts, the same Wilson range as LeBox's own, outcomes and steps, drift that a fixed task order can't fake, the stop check |
| `test_ship.py` | the exact bounds against scipy, the YES / NOT YET / NO verdict, and that the page never shows a number that contradicts it |
| `test_helper.py` | the stopping rule: simulated robots are checked after every try, and wrong answers must stay at or under 5% |
| `test_extras.py` | several failure reasons in one try, the drift check against scipy (and how often it raises a false alarm), and the audit line and file fingerprint on the ship page |

The result files these tests read are made up by the tests themselves and written to a temporary folder.

## The online tool

The tool at [howsure.dev/tool](https://howsure.dev/tool/) runs a copy of howsure written for the browser (`docs/tool/howsure_engine.js`). These scripts check that the copy says exactly what `howsure.py` says, down to whole ship reports character for character. They need Node as well as Python:

```
python tests/browser/make_cases.py && node tests/browser/compare.js
python tests/browser/make_more_cases.py && node tests/browser/compare_more.js
python tests/browser/tasks_check.py
```

The first step runs `howsure.py` on thousands of made-up inputs and saves what it says in `tests/browser/cases/` (safe to delete afterwards). The second step runs the browser copy on the same inputs and counts every difference. Together they make over 130,000 checks, and the count of mismatches must be 0.
