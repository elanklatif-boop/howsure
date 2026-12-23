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

// a named percentage right after a count is its own result, not a repeat of the count
for (const text of ["A 19/20, B 85%", "A 19/20 B 85%", "A 19/20; B: 85%", "A 19/20 (95%), B 85%", "A 95% (19/20), B 85% (17/20)", "A 19/20 (seed 1), B 85%", "A got 19 of 20 and B got 85%"])
  assert.deepStrictEqual(got(text, { tries: 20 }), [["A", 19, 20], ["B", 17, 20]], text);
assert.deepStrictEqual(got("A 19/20, B 85, C 90", { tries: 20, plain: true }), [["A", 19, 20], ["B", 17, 20], ["C", 18, 20]]);
assert.strictEqual(P.parse("A 19/20, B 85%").warnings[0].kind, "notries");

// the same result written twice, or a count with its range, is one result with no warnings
for (const text of ["A 19/20 (95%)", "A 95% (19/20)", "A 19/20 = 95%", "A 19/20, 95%", "A 19/20 or 95%", "A 19/20 success rate 95%", "A 19/20 trials (95%)", "A 19/20 (95% CI 76% to 99%)", "A 19/20, 95% CI 76% to 99%", "A 19/20 [76.4%, 99.1%]", "A 19/20 \u00B1 5%", "A 19 of 20 so far = 95%", "A 19 successes out of 20 tries looks like 95%"]) {
  const one = P.parse(text, { tries: 20 });
  assert.deepStrictEqual([one.results.map(x => [x.label, x.s, x.n]), one.warnings], [[["A", 19, 20]], []], text);
}

// a rate column that repeats the count beside it is one result, but two methods with the same score are two
assert.deepStrictEqual(got("A | 19/20 | 95%", { tries: 20 }), [["A", 19, 20]]);
assert.deepStrictEqual(got("Policy | Passed | Success rate\nA | 19/20 | 95%\nB | 17/20 | 85%", { tries: 20 }).map(x => [x[1], x[2]]), [[19, 20], [17, 20]]);
assert.deepStrictEqual(got("Task | ACT | pi0.5\nCup | 19/20 | 95%", { tries: 20 }), [["Cup, ACT", 19, 20], ["Cup, pi0.5", 19, 20]]);

// a nameless percentage beside a count that doesn't match it is skipped with a warning, never silently
for (const text of ["A 19/20, 85%", "A 85% (19/20)"]) assert.deepStrictEqual(P.parse(text, { tries: 20 }).warnings.map(w => w.kind), ["unclear"], text);

// "over 5 seeds" isn't a result
assert.deepStrictEqual(got("ACT 15/20 over 5 seeds", { tries: 20, plain: true }), [["ACT", 15, 20]]);

// names with digits (pi0, GR00T) aren't read as percentages
assert.deepStrictEqual(got("GR00T N1.6 50.0\npi0 35.0", { tries: 20, plain: true }), [["GR00T N1.6", 10, 20], ["pi0", 7, 20]]);

// share links round-trip
assert.deepStrictEqual(P.decode(encodeURIComponent(P.encode([{ label: "a|b~c", s: 3, n: 4 }]))), [{ label: "a b c", s: 3, n: 4 }]);
assert.strictEqual(P.arxivId("https://arxiv.org/abs/2606.08881v2"), "2606.08881");

console.log("paper parser: all checks passed");
