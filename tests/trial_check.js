// Checks for the robot trial page (docs/trial/trial.js). Run: node tests/trial_check.js
const assert = require("assert");
const T = require("../docs/trial/trial.js"), HS = require("../docs/tool/howsure_engine.js");
const o = { job: "pick", success: "right box", need: 0.9, claim: 0.98, planned: "" };
// sizes checked by brute force against howsure.py
for (const [need, claim, tries, failures] of [[0.9, 0.95, 179, 11], [0.9, 0.98, 61, 2], [0.8, 0.95, 30, 2], [0.95, 0.99, 124, 2]])
  assert.deepStrictEqual(T.fairTrial(need, claim), { tries, failures });
// every suggested trial keeps both promises, and nothing shorter does
for (const need of [0.5, 0.7, 0.8, 0.9, 0.95]) for (const claim of [0.9, 0.95, 0.98, 0.99]) {
  if (claim - need < 0.03) continue;
  const f = T.fairTrial(need, claim); assert.ok(f, `${need} ${claim}`);
  assert.ok(T.passes(f.tries, f.failures, need) <= 0.05 && T.passes(f.tries, f.failures, claim) >= 0.8);
  for (let n = 1; n < f.tries; n++) assert.ok(T.passes(n, T.allowed(n, need), claim) < 0.8, `${n} tries would do for ${need} ${claim}`);
}
// the sentence at the top of the page: 19 of 20 is about 76% to 99%, and 20 clean tries don't show 90%
const [lo, hi] = HS.successRange(19, 20); assert.strictEqual(Math.round(lo * 100), 76); assert.strictEqual(Math.round(hi * 100), 99);
assert.strictEqual(T.allowed(20, 0.9), -1); assert.strictEqual(T.allowed(28, 0.9), -1); assert.strictEqual(T.allowed(29, 0.9), 0);
assert.strictEqual(T.design({ ...o, planned: "20" }).mine.enough, false); assert.strictEqual(T.design({ ...o, planned: "50" }).mine.failures, 1);
// bad input gets a reason
for (const bad of [{ job: "" }, { success: " " }, { need: 0.3 }, { claim: 1 }, { claim: 0.9 }, { claim: 0.8 }, { planned: "2.5" }, { planned: "0" }, { need: NaN }, { need: 0.9, claim: 0.901 }])
  assert.ok(T.design({ ...o, ...bad }).problems.length, JSON.stringify(bad));
// the agreement and its fingerprint
const a = T.agreement(o, T.fairTrial(0.9, 0.98));
assert.ok(a.text.includes("Run: exactly 61 tries") && a.text.includes("Pass: at most 2 failures") && a.text.includes("none, every try counts") && /^[0-9a-f]{12}$/.test(a.fingerprint));
assert.notStrictEqual(a.fingerprint, T.agreement({ ...o, job: "place" }, a).fingerprint);
// results against the agreement
const kind = (r, f) => T.report(a, r, f).kind;
assert.strictEqual(kind(61, 0), "passed"); assert.strictEqual(kind(61, 2), "passed"); assert.strictEqual(kind(61, 3), "failed"); assert.strictEqual(kind(20, 3), "failed");
assert.strictEqual(kind(40, 0), "unfinished"); assert.strictEqual(kind(80, 2), "changed"); assert.strictEqual(kind(61, 62), "bad"); assert.strictEqual(kind(NaN, 0), "bad"); assert.strictEqual(kind(61, NaN), "bad"); assert.strictEqual(kind(0, 0), "bad");
assert.ok(T.report(a, 61, 3).lines.join(" ").includes("doesn't prove")); assert.ok(T.report(a, 61, 25).lines.join(" ").includes("very likely not good enough"));
console.log("All trial checks passed.");
