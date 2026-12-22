"""
The browser's tasks command must print exactly what howsure.py prints.
Makes a few hundred random tables, runs both, and compares every line. Run: python tests/browser/tasks_check.py   (needs node)
"""
import contextlib, io, json, os, random, subprocess, sys, tempfile, types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
import howsure as h

rng = random.Random(2026)
NAMES = ["act", "pi0", "smolvla", "Diffusion Policy", "π0.5", "run-b", "X"]

def table():
    n_tasks, n_pol = rng.randint(2, 24), rng.randint(1, 5)
    style = rng.choice(["once", "same", "same", "uneven"])
    delim = rng.choice([",", ",", ";", "\t"])
    head = [rng.choice(["task", "Task", "task_name"]), rng.choice(["policy", "model", "Method"]), rng.choice(["successes", "passed", "success"]), rng.choice(["tries", "rollouts", "episodes", "n"])]
    with_group = rng.random() < 0.4
    if with_group:
        head.insert(0, rng.choice(["robot", "group", "suite"]))
    pols = rng.sample(NAMES, n_pol)
    skill = {p: rng.random() for p in pols}
    lines = [delim.join(head)]
    per_task = rng.choice([4, 10, 20, 50])
    for i in range(n_tasks):
        hard = rng.betavariate(0.8, 0.8)
        task = f"task {i}" if rng.random() < 0.9 else f"it's {i}"
        for p in pols:
            if rng.random() < 0.04 and n_tasks > 4:
                continue  # this policy skipped the task
            tries = 1 if style == "once" else per_task if style == "same" else rng.choice([1, 3, 7, 10, 12])
            rate = min(0.98, max(0.02, (hard + skill[p]) / 2))
            succ = sum(rng.random() < rate for _ in range(tries))
            row = [task, p, str(succ), str(tries)]
            if with_group:
                row.insert(0, f"arm{i % 3}")
            lines.append(delim.join(row))
        if rng.random() < 0.05:
            lines.append("")
    return "\n".join(lines) + "\n"

BAD = ["task,policy,successes\na,P,1\n", "task,policy,successes,tries\na,P,6,5\n", "task,policy,successes,tries\na,P,x,5\n",
       "task,policy,successes,tries\na,P,1,5\na,P,2,5\n", "task,policy,successes,tries\na,P,1,5\n", "task,policy,successes,tries\n",
       "task,policy,successes,tries\na,P,1,0\nb,P,1,1\n", "task,policy,successes,tries\nit's,P,1,2\nit's,P,1,2\n", "task,policy,successes,tries\na,P,1\nb,P,1,1\n"]

def python_says(path, conf, all_pairs):
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            h.cmd_tasks(types.SimpleNamespace(file=path, confidence=conf, all_pairs=all_pairs))
        return out.getvalue().rstrip("\n").split("\n")
    except ValueError as e:
        return ["ERROR " + str(e)]

work = tempfile.mkdtemp()
cases = []
for i, text in enumerate([table() for _ in range(400)] + BAD):
    name = os.path.join(work, f"t{i}.csv")
    with open(name, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    conf, all_pairs = rng.choice([0.95, 0.95, 0.9, 0.99]), rng.random() < 0.3
    cases.append({"text": text, "name": name, "conf": conf, "all": all_pairs, "out": python_says(name, conf, all_pairs)})
cases_file = os.path.join(work, "cases.json")
json.dump(cases, open(cases_file, "w", encoding="utf-8"))

JS = r"""
const H = require(process.argv[2]), cases = JSON.parse(require("fs").readFileSync(process.argv[3], "utf8"));
let bad = 0, errors = 0;
for (const c of cases) {
  let out;
  try { out = H.cmdTasks(c.text, c.name, c.conf, c.all).lines; } catch (e) { out = ["ERROR " + e.message]; }
  if (out[0].startsWith("ERROR")) errors++;
  if (out.join("\n") !== c.out.join("\n") && bad++ < 8) {
    for (let i = 0; i < Math.max(out.length, c.out.length); i++) if (out[i] !== c.out[i]) { console.log("DIFF in " + c.name + "\n  py: " + c.out[i] + "\n  js: " + out[i]); break; }
  }
}
console.log(bad ? bad + " of " + cases.length + " tables differ" : "All " + cases.length + " tables match (" + errors + " refused the same way).");
process.exit(bad ? 1 : 0);
"""
js_file = os.path.join(work, "check.js")
open(js_file, "w").write(JS)
done = subprocess.run(["node", js_file, os.path.join(ROOT, "docs", "tool", "howsure_engine.js"), cases_file], capture_output=True, text=True)
print((done.stdout + done.stderr).strip())
sys.exit(done.returncode)
