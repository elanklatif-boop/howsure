// howsure.dev/trial: a robot trial that the seller and the buyer agree on before it starts.
(function (root, make) {
  if (typeof module === "object" && module.exports) module.exports = make(require("../tool/howsure_engine.js"), require("../plan/plan.js"));
  else root.HSTrial = make((0, eval)("HS"), root.HSPlan);
})(typeof self !== "undefined" ? self : this, function (HS, P) {
  "use strict";
  const MOST = 3000, RISK = 0.05, GOOD = 0.8;
  const clean = s => String(s == null ? "" : s).replace(/\s+/g, " ").trim();
  const pct = x => { const v = Math.round(x * 1000) / 10; return (v % 1 ? v.toFixed(1) : v.toFixed(0)) + "%"; };
  const share = x => x < 0.01 ? "less than 1%" : x > 0.99 ? "more than 99%" : "about " + Math.round(x * 100) + "%";
  const fails = c => c === 0 ? "no failures" : c === 1 ? "at most 1 failure" : `at most ${c} failures`;

  // the most failures n tries can allow while a robot only at `need` still passes 5% of the time or less (-1: not even a clean run is enough)
  function allowed(n, need) {
    let c = -1;
    while (c + 1 < n && HS.binomCdf(c + 1, n, 1 - need) <= RISK) c++;
    return c;
  }
  const passes = (n, c, rate) => c < 0 ? 0 : HS.binomCdf(c, n, 1 - rate);

  // the shortest trial that a robot as good as claimed passes at least 80% of the time
  function fairTrial(need, claim) {
    let c = 0;
    for (let n = 1; n <= MOST; n++) {
      if (HS.binomCdf(c, n, 1 - need) > RISK) continue;          // n tries can't allow c failures yet
      if (passes(n, c, claim) >= GOOD) return { tries: n, failures: c };
      c++;                                                          // allow one more, which takes more tries
    }
    return null;
  }

  function design(o) {
    const problems = [], need = Number(o.need), claim = Number(o.claim), planned = o.planned === "" || o.planned == null ? null : Number(o.planned);
    if (!clean(o.job)) problems.push("Say what the robot has to do.");
    if (!clean(o.success)) problems.push("Say what counts as a success.");
    if (!(need >= 0.5 && need <= 0.99)) problems.push("The rate the buyer needs has to be from 50% to 99%.");
    if (!(claim > 0 && claim <= 0.999)) problems.push("The rate the seller claims has to be under 100%. Nobody can show 100%.");
    else if (!(claim > need)) problems.push("The claim has to be higher than what the buyer needs. If they are the same, no trial can settle it.");
    if (planned !== null && !(Number.isInteger(planned) && planned >= 1 && planned <= MOST)) problems.push(`The number of tries has to be a whole number from 1 to ${MOST}.`);
    if (problems.length) return { problems };
    const fair = fairTrial(need, claim);
    if (!fair && planned === null) return { problems: [`These two rates are too close together to settle in ${MOST} tries. Pick a lower rate for what the buyer needs, or type how many tries you can do.`] };
    let mine = null;
    if (planned !== null) {
      const c = allowed(planned, need);
      mine = { tries: planned, failures: c, enough: c >= 0, goodPasses: passes(planned, c, claim) };
    }
    return { problems, need, claim, fair: fair && { ...fair, goodPasses: passes(fair.tries, fair.failures, claim), badPasses: passes(fair.tries, fair.failures, need) }, mine, cleanRun: HS.triesNeeded(need, 0, 0.95) };
  }

  function agreement(o, trial) {
    const lines = ["howsure robot trial v1",
      `Robot from: ${clean(o.seller) || "not given"}`, `For: ${clean(o.buyer) || "not given"}`,
      `Job: ${clean(o.job)}`, `A success is: ${clean(o.success)}`,
      `A try that doesn't count: ${clean(o.excluded) || "none, every try counts"}`,
      `The buyer needs: at least ${pct(Number(o.need))}`, `The seller claims: ${pct(Number(o.claim))}`,
      `Run: exactly ${trial.tries} tries, fixed before the first one`, `Pass: ${fails(trial.failures)}`,
      "Every try is written down, including the ones that go wrong"];
    const text = lines.join("\n");
    return { text, fingerprint: P.sha256(text).slice(0, 12), tries: trial.tries, failures: trial.failures, need: Number(o.need) };
  }

  function report(a, ran, failed) {
    if (!Number.isInteger(ran) || !Number.isInteger(failed) || ran < 1 || failed < 0 || failed > ran) return { kind: "bad", head: "Check the numbers", lines: ["Tries and failures have to be whole numbers, and there can't be more failures than tries."] };
    const wins = ran - failed, [low, high] = HS.successRange(wins, ran);
    const got = `${wins} of ${ran} worked (${pct(wins / ran)}). The real rate is likely between ${pct(low)} and ${pct(high)}.`;
    if (ran > a.tries) return { kind: "changed", head: "Not the trial you agreed", lines: [`The agreement says ${a.tries} tries and ${ran} were run. Adding tries after seeing results makes a pass mean less.`, got] };
    if (failed > a.failures) {
      const lines = [`The agreement allows ${fails(a.failures).replace("at most ", "")} and there ${failed === 1 ? "was 1" : "were " + failed}.`, got];
      lines.push(high < a.need ? `The whole range is below ${pct(a.need)}, so this robot is very likely not good enough for the job as tested.` : `That doesn't prove the robot is below ${pct(a.need)}. It means this trial didn't show that it's above it.`);
      return { kind: "failed", head: "Did not pass", lines };
    }
    if (ran < a.tries) return { kind: "unfinished", head: "Not finished", lines: [`${ran} of ${a.tries} tries are done. Finish the rest before deciding, even if it looks good.`, got] };
    return { kind: "passed", head: "Passed", lines: [`The agreement allows ${fails(a.failures).replace("at most ", "")} in ${a.tries} tries and there ${failed === 1 ? "was 1" : failed === 0 ? "were none" : "were " + failed}.`, got, `A robot that is only at ${pct(a.need)} would pass this trial 5% of the time or less.`] };
  }

  return { allowed, fairTrial, design, agreement, report, passes, pct, share, fails };
});
