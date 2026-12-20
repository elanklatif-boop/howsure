// Checks for the test-plan page (docs/plan/plan.js). Run: node tests/plan_check.js
const assert = require("assert");
const crypto = require("crypto");
const P = require("../docs/plan/plan.js");

// the fingerprint is real SHA-256
for (const text of ["", "abc", "howsure test plan v1", "π0.5, 19 of 20 ✓", "x".repeat(55), "x".repeat(56), "x".repeat(64), "y".repeat(1000)])
  assert.strictEqual(P.sha256(text), crypto.createHash("sha256").update(text, "utf8").digest("hex"), "sha256 of " + JSON.stringify(text.slice(0, 20)));

// tries for the usual plans: 29 clean, 46 with one failure, 61 with two
const plan = f => P.makePlan({ what: "ACT, block to bin", target: 0.9, failures: f, conf: 0.95 });
assert.deepStrictEqual([0, 1, 2, 3].map(f => plan(f).tries), [29, 46, 61, 76]);
assert.strictEqual(P.makePlan({ what: "x", target: 0.961, failures: 0, conf: 0.95 }).tries, 76);
for (const f of [0, 1, 2, 3, 4, 5]) assert.ok(plan(f).backs >= 0.9 && plan(f).backs < 0.91, "a pass backs the target and not much more");

// the plan text is fixed, and the fingerprint follows every word of it
const p1 = P.makePlan({ what: "  ACT,   block to bin ", target: 0.9, failures: 1, conf: 0.95, excluded: "block knocked over before the arm moves", by: "elan" });
assert.strictEqual(p1.text, ["howsure test plan v1", "Testing: ACT, block to bin", "Claim: at least 90% success, with 95% confidence",
  "Run: exactly 46 tries, fixed before the first try", "Pass: at most 1 failure", "A try that doesn't count: block knocked over before the arm moves", "Planned by: elan"].join("\n"));
assert.strictEqual(p1.fingerprint, crypto.createHash("sha256").update(p1.text, "utf8").digest("hex").slice(0, 12));
assert.notStrictEqual(p1.fingerprint, P.makePlan({ what: "ACT, block to bin", target: 0.9, failures: 1, conf: 0.95, excluded: "block knocked over", by: "elan" }).fingerprint);
assert.ok(plan(0).text.includes("Pass: no failures") && plan(0).text.includes("none, every try counts") && !plan(0).text.includes("Planned by"));
assert.ok(plan(3).text.includes("Pass: at most 3 failures"));

// bad input is refused with a reason
for (const bad of [{ what: "", target: 0.9, failures: 0 }, { what: "x", target: 0.3, failures: 0 }, { what: "x", target: 0.999, failures: 0 },
  { what: "x", target: 0.9, failures: 6 }, { what: "x", target: 0.9, failures: 1.5 }, { what: "x", target: 0.9, failures: 0, conf: 0.5 }])
  assert.ok(P.makePlan(bad).problems.length >= 1, JSON.stringify(bad));

// a link carries the whole plan
const back = P.decode(P.encode(p1));
assert.strictEqual(back.text, p1.text); assert.strictEqual(back.fingerprint, p1.fingerprint);
assert.strictEqual(P.decode("not%20json"), null); assert.strictEqual(P.decode(encodeURIComponent('["",0.9,0,0.95,"",""]')), null);
assert.ok(P.planLink(p1).startsWith("https://howsure.dev/plan/#p="));
const issue = P.issueLink(p1);
assert.ok(issue.startsWith("https://github.com/elanklatif-boop/howsure/issues/new?title=Test%20plan%3A%20"));
assert.ok(decodeURIComponent(issue).includes(p1.fingerprint) && decodeURIComponent(issue).includes(p1.text));
assert.ok(issue.length < 6000, "the issue link stays short enough for a browser");

// what happened, against the plan (46 tries, at most 1 failure)
const kind = (ran, failed) => P.judgeResult(p1, ran, failed).kind;
assert.strictEqual(kind(46, 0), "passed"); assert.strictEqual(kind(46, 1), "passed");
assert.strictEqual(kind(46, 2), "failed"); assert.strictEqual(kind(20, 2), "failed", "stopping once the pass is out of reach is fine");
assert.strictEqual(kind(29, 0), "unfinished", "stopping early because it looks good is not the plan");
assert.strictEqual(kind(61, 2), "changed", "extra tries are not the plan"); assert.strictEqual(kind(60, 0), "changed");
assert.strictEqual(kind(46, 47), "bad"); assert.strictEqual(kind(NaN, 0), "bad"); assert.strictEqual(kind(46.5, 0), "bad");
const pass = P.judgeResult(p1, 46, 1);
assert.ok(pass.backs >= 0.9 && pass.lines.join(" ").includes("at least 90") && pass.lines.join(" ").includes(p1.fingerprint));
assert.ok(P.judgeResult(p1, 46, 0).backs > 0.93);

// the chance a robot passes: one that is only at the target gets through at most 5% of the time
for (const f of [0, 1, 2, 3, 4, 5]) assert.ok(P.passChance(plan(f), 0.9) <= 0.05);
assert.ok(Math.abs(P.passChance(plan(0), 0.9) - 0.0471) < 0.0005);
assert.ok(P.passChance(plan(0), 0.95) < 0.25 && P.passChance(plan(3), 0.95) > 0.4, "allowing failures helps a good robot pass");

// the peeking table on the page: stop at 29 if clean, else go on to 46 allowing 1, else to 61 allowing 2
const HS = require("../docs/tool/howsure_engine.js");
const pmf = (k, n, q) => HS.binomCdf(k, n, q) - (k ? HS.binomCdf(k - 1, n, q) : 0), q = 0.1;
const two = pmf(0, 29, q) + pmf(1, 29, q) * pmf(0, 17, q);
let three = pmf(0, 29, q);
for (let a = 1; a <= 2; a++) for (let b = 0; a + b <= 2; b++) three += pmf(a, 29, q) * pmf(b, 17, q) * (a + b <= 1 ? 1 : HS.binomCdf(2 - a - b, 15, q));
assert.strictEqual((100 * two).toFixed(1), "7.2"); assert.strictEqual((100 * three).toFixed(1), "9.0");

console.log("All test-plan checks passed.");
