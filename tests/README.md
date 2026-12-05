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
| `test_ship.py` | the exact bounds against scipy, the YES / NOT YET / NO verdict, and that the page never shows a number that contradicts it |
| `test_helper.py` | the stopping rule: simulated robots are checked after every try, and wrong answers must stay at or under 5% |
| `test_extras.py` | several failure reasons in one try, the drift check against scipy (and how often it raises a false alarm), and the audit line and file fingerprint on the ship page |

The result files these tests read are made up by the tests themselves and written to a temporary folder.
