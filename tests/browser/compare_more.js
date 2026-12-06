// Step 2 for scores, lerobot results, plans and the step-by-step test. Run make_more_cases.py first.
const path = require("path");
const WORK = path.join(__dirname, "cases") + path.sep;
const H = require(path.join(__dirname, "..", "..", "docs", "tool", "howsure_engine.js"));
const fs = require("fs");
const ROOT = WORK + "more/";
const C = JSON.parse(fs.readFileSync(WORK + "cases2.json", "utf8"));
let bad = 0, checks = 0; const tally = {};
const show = (kind, ...a) => { tally[kind] = (tally[kind] || 0) + 1; if (bad++ < 30) console.log("DIFF", kind, ...a); };
const firstDiff = (a, b) => { let i = 0; while (i < a.length && i < b.length && a[i] === b[i]) i++; return `line ${i}\n  py: ${b[i]}\n  js: ${a[i]}`; };
const read = p => fs.readFileSync(p, "utf8");

for (const [x, num, g, g3, f2, f1, f0] of C.format) {
  checks++;
  const got = [H.num(x), H.pyG(x), H.pyG(x, 3), H.fixed(x, 2), H.fixed(x, 1), H.fixed(x, 0)], want = [num, g, g3, f2, f1, f0];
  if (got.join("|") !== want.join("|")) show("format", x, want.join("|"), got.join("|"));
}
for (const c of C.random) {
  checks++;
  const r = new H.PyRandom(BigInt(c.seed)), draws = c.ns.map(n => r.randbelow(n));
  const x = Array.from({ length: c.shuffled.length }, (_, i) => i); r.shuffle(x);
  const smp = r.sample(Array.from({ length: c.n }, (_, i) => i), c.k), after = r.randbelow(1000);
  if (JSON.stringify([draws, x, smp, after]) !== JSON.stringify([c.draws, c.shuffled, c.sample, c.after])) show("random", c.seed);
}
const code = v => (v === "YES" ? 1 : v === "NO" ? 2 : 0);
for (const c of C.settled) {
  if (c.grid) { let i = 0; for (let s = 0; s <= 60; s++) for (let f = 0; f <= 60; f++) { checks++; if (code(H.settledAnyTime(s, f, c.t, H.earlyStopConfidence(c.c))) !== c.grid[i++]) show("settled", c.t, c.c, s, f); } }
  else {
    checks++;
    const js = code(H.settledAnyTime(c.s, c.f, c.t, H.earlyStopConfidence(c.c)));
    if (js !== c.v) show("settled", JSON.stringify(c), js);
  }
}
for (const c of C.scores) {
  checks++;
  let lines = null, err = null;
  try { lines = H.cmdScores(read(ROOT + "scores/" + c.file), c.file, c.conf, c.seed, c.low).lines; } catch (e) { err = e.message; }
  if (c.lines === null) { if (!err) show("scores: py refused, js did not", c.file, c.err); else if (!c.err.endsWith(err) && c.err !== err) show("scores error text", c.err, "|", err); continue; }
  if (err) { show("scores: js refused", c.file, err); continue; }
  if (lines.join("\n") !== c.lines.join("\n")) show("scores", c.file, firstDiff(lines, c.lines));
}
let ships = 0;
for (const c of C.lerobot) {
  checks++;
  let lines = null, err = null, runs;
  try {
    runs = c.runs.map(r => { const name = r.split("/").pop(), d = ROOT + r + "/task_descriptions.json";
      const [episodes, taskText] = H.readLerobot(read(ROOT + r + "/eval_info.json"), name, fs.existsSync(d) ? read(d) : null); return { name, episodes, taskText }; });
    lines = H.cmdLerobot(runs, c.conf, c.target, c.allt).lines;
  } catch (e) { err = e.message; }
  if (c.lines === null) { if (!err) show("lerobot: py refused, js did not", c.runs[0], c.err); continue; }
  if (err) { show("lerobot: js refused", c.runs[0], err); continue; }
  if (lines.join("\n") !== c.lines.join("\n")) { show("lerobot", c.runs.join(" "), firstDiff(lines, c.lines)); continue; }
  if (c.ship) {
    checks++;
    const name = c.runs[0].split("/").pop();
    let res, e2 = null;
    try { res = H.shipLerobot(read(ROOT + c.runs[0] + "/eval_info.json"), name, name, c.ship.target, c.conf, []); } catch (e) { e2 = e.message; }
    if (c.ship.err) { if (!e2) show("lerobot ship: py refused", name); continue; }
    if (e2) { show("lerobot ship: js refused", name, e2); continue; }
    if (H.shipCommand(name, c.ship.target, c.conf, null, []) !== c.ship.audit.command) { show("lerobot ship command", c.ship.audit.command); continue; }
    const page = H.shipPage(res.facts, name, "bench", c.ship.audit, "TODAY");
    if (page !== c.ship.page) show("lerobot ship page", name, firstDiff(page.split("\n"), c.ship.page.split("\n"))); else ships++;
  }
}
for (const c of C.plan) {
  checks++;
  let lines = null, csv = null, err = null;
  try {
    const spots = H.resolveSpots(c.spots), b = H.parseList(c.brains), brains = b.length ? b : ["robot"];
    if (!(c.t > 0 && c.t < 1)) throw new Error("target");
    const [rows, total, perSpot, allowed] = H.makePlan(c.t, c.f, c.c, spots, brains, c.seed);
    lines = H.planLines(c.t, c.f, c.c, spots, brains, c.seed, total, perSpot, allowed); csv = H.planCsv(rows);
  } catch (e) { err = e.message; }
  if (c.lines === null) { if (!err) show("plan: py refused, js did not", JSON.stringify(c).slice(0, 120)); continue; }
  if (err) { show("plan: js refused", err, c.spots); continue; }
  if (lines.join("\n") !== c.lines.join("\n")) { show("plan lines", firstDiff(lines, c.lines)); continue; }
  if (csv !== c.csv) show("plan csv", c.spots, c.brains, c.seed);
}
let phases = 0;
for (const c of C.test) {
  let existing = null;
  for (const ph of c.phases) {
    checks++; phases++;
    let res = null, err = null;
    try { res = H.simulateTest({ target: c.t, conf: c.c, path: c.file, failures: c.f, spots: c.spots, brains: c.brains, seed: c.seed, keepGoing: c.keep, existing }, ph.answers); } catch (e) { err = e.message; }
    if (ph.lines === null) { if (!err) show("test: py refused, js did not", c.file, ph.err); break; }
    if (err) { show("test: js refused", c.file, err); break; }
    if (res.lines.join("\n") !== ph.lines.join("\n")) { show("test lines", c.file, firstDiff(res.lines, ph.lines)); break; }
    if (res.csv !== ph.csv) { show("test csv", c.file); break; }
    existing = ph.csv;
  }
}
console.log(`checks ${checks}, mismatches ${bad}`, JSON.stringify(tally), `| lerobot ship pages identical ${ships}, test phases ${phases}`);
