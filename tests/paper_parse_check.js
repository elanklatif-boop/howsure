// Checks for the paste-a-paper parser (docs/paper/paper.js). Run: node tests/paper_parse_check.js
const assert = require("assert");
const P = require("../docs/paper/paper.js");
const got = (text, opts) => P.parse(text, opts).results.map(r => [r.label, r.s, r.n]);

assert.deepStrictEqual(got("Pen Transfer: ACT 15/20, SmolVLA 14/20, pi0.5 19/20\nObject Packing: ACT 2 of 20, pi0.5 10 out of 20"), [
  ["Pen Transfer, ACT", 15, 20], ["Pen Transfer, SmolVLA", 14, 20], ["Pen Transfer, pi0.5", 19, 20],
  ["Object Packing, ACT", 2, 20], ["Object Packing, pi0.5", 10, 20]]);

// a table with a header row, percentages as plain numbers
assert.deepStrictEqual(got("Method | Pick | Place\nACT | 95.0 | 60.0\nDiffusion | 100 | 85", { tries: 20, plain: true }), [
  ["ACT, Pick", 19, 20], ["ACT, Place", 12, 20], ["Diffusion, Pick", 20, 20], ["Diffusion, Place", 17, 20]]);

// tab-separated table copied from a web page
assert.deepStrictEqual(got("Task\tACT\tpi0.5\nPen Transfer\t15/20\t19/20"), [["Pen Transfer, ACT", 15, 20], ["Pen Transfer, pi0.5", 19, 20]]);

// a percentage that can't come from 20 tries is skipped with a warning
const r = P.parse("ACT reached 95% and DP 72%.", { tries: 20 });
assert.deepStrictEqual(r.results.map(x => [x.s, x.n]), [[19, 20]]);
assert.strictEqual(r.warnings[0].kind, "nofit");

// percentages without a number of tries are skipped with a warning
assert.strictEqual(P.parse("ACT 95%").warnings[0].kind, "notries");

// dates aren't counts, and "19/20 (95%)" is one result, not two
assert.deepStrictEqual(got("Run on 12/2026: 19/20 (95%)", { tries: 20 }).map(x => [x[1], x[2]]), [[19, 20]]);

// "49 successes in 120 trials" and the same count again as 49/120 is one result
assert.deepStrictEqual(got("candy picking records 49 successes in 120 trials, 49/120 overall").map(x => [x[1], x[2]]), [[49, 120]]);

// two methods with the same count on one line are two results
assert.deepStrictEqual(got("Cup: AAC 16/20, AutoHorizon 15/20, IGAC 16/20"), [["Cup, AAC", 16, 20], ["Cup, AutoHorizon", 15, 20], ["Cup, IGAC", 16, 20]]);

// names with digits (pi0, GR00T) aren't read as percentages
assert.deepStrictEqual(got("GR00T N1.6 50.0\npi0 35.0", { tries: 20, plain: true }), [["GR00T N1.6", 10, 20], ["pi0", 7, 20]]);

// share links round-trip
assert.deepStrictEqual(P.decode(encodeURIComponent(P.encode([{ label: "a|b~c", s: 3, n: 4 }]))), [{ label: "a b c", s: 3, n: 4 }]);
assert.strictEqual(P.arxivId("https://arxiv.org/abs/2606.08881v2"), "2606.08881");

console.log("paper parser: all checks passed");
