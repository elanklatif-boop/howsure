// Step 2 of the browser check: the page's engine must say exactly what howsure.py said. Run make_cases.py first.
const path = require("path");
const WORK = path.join(__dirname, "cases") + path.sep;
const H = require(path.join(__dirname, "..", "..", "docs", "tool", "howsure_engine.js"));
const fs = require("fs");
const cases = JSON.parse(fs.readFileSync(WORK + "cases.json", "utf8"));
let bad = 0, checks = 0;
const show = (...a) => { if (bad++ < 25) console.log("DIFF", ...a); };
const eqLines = (a, b, tag, c) => { checks++; if (a.join("\n") !== b.join("\n")) show(tag, JSON.stringify(c).slice(0, 160), "\n  py:", b.join(" | "), "\n  js:", a.join(" | ")); };
for (const c of cases.range) eqLines(H.cmdRange(c.s, c.n, c.c), c.out, "range", { s: c.s, n: c.n, c: c.c });
for (const c of cases.need) { let out; try { out = H.cmdNeed(c.t, c.f, c.c).lines; } catch (e) { out = ["ERROR"]; } eqLines(out, c.out, "need", { t: c.t, f: c.f, c: c.c }); }
for (const c of cases.compare) eqLines(H.cmdCompare(c.a, c.an, c.b, c.bn, c.c).lines, c.out, "compare", { a: c.a, an: c.an, b: c.b, bn: c.bn, c: c.c });
for (const c of cases.matched) {
  checks++;
  const p = H.matchedLuck(c.oa, c.ob), line = H.gapLine(p, 1 - c.c, "A and B were equally good", "a split this lopsided");
  if (Math.abs(p - c.p) > 1e-12 * Math.max(1, c.p) && Math.abs(p - c.p) / c.p > 1e-9) show("matched p", c.oa, c.ob, c.p, p);
  if (line !== c.line) show("matched line", c.oa, c.ob, "\n  py:", c.line, "\n  js:", line);
  const g = H.matchedGapRange(c.oa, c.ob, c.n, c.c);
  if (g.some((v, i) => Math.abs(v - c.gap[i]) > 1e-12)) show("matched gap", c.oa, c.ob, c.n, c.gap, g);
}
const near = (a, b) => a === b || (typeof a === "number" && typeof b === "number" && Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(b)));
function same(a, b, path) {
  if (a instanceof Map) a = [...a.entries()];
  if (Array.isArray(b)) { if (!Array.isArray(a) || a.length !== b.length) return path + " length"; for (let i = 0; i < b.length; i++) { const r = same(a[i], b[i], path + "[" + i + "]"); if (r) return r; } return null; }
  if (b && typeof b === "object") { for (const k of Object.keys(b)) { const r = same(a == null ? undefined : a[k], b[k], path + "." + k); if (r) return r; } return null; }
  return near(a, b) ? null : `${path}: py=${JSON.stringify(b)} js=${JSON.stringify(a)}`;
}
for (const c of cases.claims) {
  checks++;
  const v = H.judge(c.s, c.n, c.t, c.c), lo = H.pctFloor(H.atLeast(c.s, c.n, c.c), c.t), hi = H.pctCeil(H.atMost(c.s, c.n, c.c), c.t);
  if (H.claimVerdict(c.s, c.n, c.t, c.c) !== c.say) { show("say", JSON.stringify(c), H.claimVerdict(c.s, c.n, c.t, c.c)); continue; }
  if (v !== c.v || lo !== c.lo || hi !== c.hi) { show("claim", JSON.stringify(c), v, lo, hi); continue; }
  if (v === "NOT YET") {
    const fewest = H.triesNeeded(c.t, 0, c.c);
    if (fewest !== c.fewest || H.about(H.chanceToPass(fewest, 0, c.s / c.n)) !== c.chance) show("fewest", JSON.stringify(c));
    if ("plan" in c) { const pl = H.easierPlan(c.t, c.s / c.n, c.c); if (JSON.stringify(pl) !== JSON.stringify(c.plan)) show("plan", JSON.stringify(c), pl); }
  }
}
for (const c of cases.drift) {
  checks++;
  const d = H.driftCheck(c.o.map(Boolean), c.c);
  if ((d === null) !== (c.line === null)) { show("drift null", c.o.length); continue; }
  if (d && (H.driftLine(d) !== c.line || d.moved !== c.moved)) show("drift", c.o.length, "\n  py:", c.line, "\n  js:", H.driftLine(d));
}
let okBoth = 0, errBoth = 0;
for (const c of cases.cplan) {
  checks++;
  let r = null, err = null;
  try { r = H.triesToCompare(c.a, c.b, c.c, c.ch); } catch (e) { err = e.message; }
  if (c.n === null) { if (!err) show("cplan: py refused, js did not", JSON.stringify(c)); continue; }
  if (err) { show("cplan: js refused", err, JSON.stringify(c)); continue; }
  if (r[0] !== c.n || r[1] !== c.exact || r[2] !== c.got) { show("cplan", JSON.stringify(c).slice(0, 160), r); continue; }
  const lines = H.cmdComparePlan(c.a, c.b, c.c, c.ch).lines;
  if (lines.join("\n") !== c.lines.join("\n")) { show("cplan lines", "\n  py:", c.lines.join(" | "), "\n  js:", lines.join(" | ")); continue; }
  if ("m" in c) {
    if (H.chanceToTell(c.m, Math.max(c.a, c.b), Math.min(c.a, c.b), c.c) !== c.tell) show("chanceToTell", c.m, c.a, c.b, c.tell);
    if (JSON.stringify(H.fisherCutoffs(c.m, 1 - c.c)) !== JSON.stringify(c.cut)) show("fisherCutoffs", c.m, c.c);
  }
}
for (const c of cases.ship) {
  checks++;
  const text = fs.readFileSync(WORK + "csv/" + c.file, "utf8");
  let res, err = null;
  try { res = H.ship(text, c.file, c.target, c.conf, c.brain, c.rare); } catch (e) { err = e; }
  if (!c.ok) { if (!err) show("ship: py errored, js did not", c.file, c.err); else errBoth++; continue; }
  if (err) { show("ship: js errored, py did not", c.file, err.message); continue; }
  const d = same(res.facts, c.facts, "facts");
  if (d) { show("ship facts", c.file, c.target, c.conf, JSON.stringify(c.rare), d); continue; }
  if (res.blanks !== c.blanks) { show("blanks", c.file, c.blanks, res.blanks); continue; }
  const cmd = H.shipCommand(c.file, c.target, c.conf, c.brain, c.rare);
  if (cmd !== c.audit.command) { show("command", "\n  py:", c.audit.command, "\n  js:", cmd); continue; }
  const page = H.shipPage(res.facts, c.file, c.cond, c.audit, "TODAY", c.tfrom);
  if (page !== c.page) {
    const a = page.split("\n"), b = c.page.split("\n"); let i = 0; while (i < a.length && a[i] === b[i]) i++;
    let j = 0; const x = a[i] || "", y = b[i] || ""; while (j < x.length && x[j] === y[j]) j++;
    show("page", c.file, "line", i, "\n  py:", y.slice(Math.max(0, j - 60), j + 100), "\n  js:", x.slice(Math.max(0, j - 60), j + 100));
    continue;
  }
  okBoth++;
}
console.log(`checks ${checks}, mismatches ${bad}; ship reports identical ${okBoth}, both refuse ${errBoth}`);
