"""OpenVLA on LIBERO, one rate per task (arXiv 2603.18342, appendix A.2). 50 episodes per task. Two ranges per suite."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from howsure import pct, success_range, tasks_range

SUITES = {
    "LIBERO-Spatial": [84, 94, 90, 94, 74, 50, 88, 80, 72, 70],
    "LIBERO-Object": [72, 54, 74, 48, 80, 74, 68, 86, 54, 70],
    "LIBERO-Goal": [52, 88, 80, 48, 88, 80, 82, 92, 84, 68],
    "LIBERO-10": [58, 80, 64, 42, 46, 70, 54, 68, 22, 38],
}
for suite, rates in SUITES.items():
    wins = sum(rates) // 2  # 50 episodes, so 84% is 42 wins
    lo, hi = success_range(wins, 500)
    _, t_lo, t_hi = tasks_range([r / 100 for r in rates])
    print(f"{suite:<15} {wins}/500  these exact tasks {pct(lo)} to {pct(hi)}   tasks like these {pct(t_lo)} to {pct(t_hi)}")
