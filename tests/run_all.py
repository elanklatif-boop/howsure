"""Run every check. From the repo folder:  python tests/run_all.py   (needs: pip install scipy statsmodels)"""
import os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ["test_howsure.py", "test_scores.py", "test_plan.py", "test_edges.py", "test_lerobot.py", "test_lebox.py", "test_ship.py", "test_helper.py", "test_extras.py", "test_check.py", "test_jsonl.py", "test_tasks.py", "test_notebook.py"]
failed = []
for name in FILES:
    start = time.time()
    done = subprocess.run([sys.executable, os.path.join(HERE, name)], capture_output=True, text=True)
    last = (done.stdout.strip().splitlines() or [done.stderr.strip()[-300:]])[-1]
    print(f"{name:<18} {'ok  ' if done.returncode == 0 else 'FAIL'} {last}   ({time.time() - start:.0f}s)")
    if done.returncode != 0:
        failed.append(name)
print()
print("Everything passed." if not failed else f"Failed: {', '.join(failed)}")
sys.exit(1 if failed else 0)
