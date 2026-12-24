// howsure test plans: fix the number of tries and the pass mark before the first try,
// give the plan a fingerprint, and later check what happened against it.
// The plan logic is plain functions so it can be tested in Node.
(function (root) {
  "use strict";

  const HS = typeof module !== "undefined" && typeof require === "function" && typeof window === "undefined"
    ? require("../tool/howsure_engine.js")
    : (typeof root.HS !== "undefined" ? root.HS : (0, eval)("HS"));

  const REPO = "https://github.com/elanklatif-boop/howsure";
  const PAGE = "https://howsure.dev/plan/";
  const CONFIDENCES = [0.9, 0.95, 0.99];
  const MAX_FAILURES = 5;

  // ---------- SHA-256, so the fingerprint is the same in every browser and in Node ----------
  const K = (() => {
    const k = [], isPrime = n => { for (let i = 2; i * i <= n; i++) if (n % i === 0) return false; return true; };
    for (let n = 2; k.length < 64; n++) if (isPrime(n)) k.push(Math.floor((Math.cbrt(n) % 1) * 4294967296) >>> 0);
    return k;
  })();
  function sha256(text) {
    const bytes = Array.from(new TextEncoder().encode(text));
    const bits = bytes.length * 8;
    bytes.push(0x80);
    while (bytes.length % 64 !== 56) bytes.push(0);
    for (let i = 7; i >= 0; i--) bytes.push(Math.floor(bits / Math.pow(2, 8 * i)) & 255);
    const h = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    const rot = (x, n) => (x >>> n) | (x << (32 - n));
    const w = new Array(64);
    for (let at = 0; at < bytes.length; at += 64) {
      for (let i = 0; i < 16; i++) w[i] = ((bytes[at + 4 * i] << 24) | (bytes[at + 4 * i + 1] << 16) | (bytes[at + 4 * i + 2] << 8) | bytes[at + 4 * i + 3]) >>> 0;
      for (let i = 16; i < 64; i++) {
        const s0 = rot(w[i - 15], 7) ^ rot(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        const s1 = rot(w[i - 2], 17) ^ rot(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
      }
      let [a, b, c, d, e, f, g, hh] = h;
      for (let i = 0; i < 64; i++) {
        const t1 = (hh + (rot(e, 6) ^ rot(e, 11) ^ rot(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) >>> 0;
        const t2 = ((rot(a, 2) ^ rot(a, 13) ^ rot(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
        hh = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
      }
      [a, b, c, d, e, f, g, hh].forEach((v, i) => { h[i] = (h[i] + v) >>> 0; });
    }
    return h.map(v => v.toString(16).padStart(8, "0")).join("");
  }

  // ---------- the plan ----------
  const oneLine = (text, most) => String(text == null ? "" : text).replace(/\s+/g, " ").trim().slice(0, most);
  const trimPct = x => String(Math.round(x * 1000) / 10);

  // what: the thing under test. target: the success rate to claim, as a share (0.9). failures: how many are allowed.
  function makePlan(input) {
    const what = oneLine(input.what, 120);
    const target = Number(input.target), failures = Number(input.failures), conf = Number(input.conf == null ? 0.95 : input.conf);
    const problems = [];
    if (!what) problems.push("Say what you are testing.");
    if (!(target >= 0.5 && target <= 0.995)) problems.push("The success rate to claim must be between 50% and 99.5%.");
    if (!Number.isInteger(failures) || failures < 0 || failures > MAX_FAILURES) problems.push(`Failures allowed must be a whole number from 0 to ${MAX_FAILURES}.`);
    if (!CONFIDENCES.includes(conf)) problems.push("Confidence must be 90%, 95% or 99%.");
    if (problems.length) return { problems };
    const tries = HS.triesNeeded(target, failures, conf);
    const plan = { what, target, failures, conf, tries, excluded: oneLine(input.excluded, 200), by: oneLine(input.by, 60) };
    plan.backs = HS.atLeast(tries - failures, tries, conf); // what a pass lets you claim; never below the target
    plan.text = planText(plan);
    plan.fingerprint = sha256(plan.text).slice(0, 12);
    return plan;
  }

  function planText(p) {
    const lines = [
      "howsure test plan v1",
      `Testing: ${p.what}`,
      `Claim: at least ${trimPct(p.target)}% success, with ${trimPct(p.conf)}% confidence`,
      `Run: exactly ${p.tries} tries, fixed before the first try`,
      `Pass: ${p.failures === 0 ? "no failures" : p.failures === 1 ? "at most 1 failure" : `at most ${p.failures} failures`}`,
      `A try that doesn't count: ${p.excluded || "none, every try counts"}`,
    ];
    if (p.by) lines.push(`Planned by: ${p.by}`);
    return lines.join("\n");
  }

  const encode = p => encodeURIComponent(JSON.stringify([p.what, p.target, p.failures, p.conf, p.excluded, p.by]));
  function decode(text) {
    try {
      const a = JSON.parse(decodeURIComponent(text));
      if (!Array.isArray(a)) return null;
      const plan = makePlan({ what: a[0], target: a[1], failures: a[2], conf: a[3], excluded: a[4], by: a[5] });
      return plan.problems ? null : plan;
    } catch (e) { return null; }
  }
  const planLink = p => `${PAGE}#p=${encode(p)}`;

  function issueLink(p) {
    const title = `Test plan: ${p.what} (${p.tries} tries, ${p.failures === 0 ? "no failures" : "at most " + p.failures + (p.failures === 1 ? " failure" : " failures")}, fingerprint ${p.fingerprint})`;
    const body = ["```", p.text, "```", "", `Fingerprint: ${p.fingerprint}`, "", `Check the result against this plan: ${planLink(p)}`, "",
      "Filed before the test was run. GitHub's time on this issue is the proof of that."].join("\n");
    return `${REPO}/issues/new?title=${encodeURIComponent(title)}&body=${encodeURIComponent(body)}`;
  }
  const registryLink = `${REPO}/issues?q=${encodeURIComponent('is:issue "Test plan:" in:title')}`;

  // the chance a robot whose true success rate is `rate` passes this plan
  const passChance = (p, rate) => HS.chanceToPass(p.tries, p.failures, rate);

  // what happened, held against the plan. triesRun and failuresSeen leave out the tries the plan says don't count.
  function judgeResult(p, triesRun, failuresSeen) {
    triesRun = Number(triesRun); failuresSeen = Number(failuresSeen);
    if (!Number.isInteger(triesRun) || !Number.isInteger(failuresSeen) || triesRun < 0 || failuresSeen < 0 || failuresSeen > triesRun)
      return { kind: "bad", headline: "Check the numbers", lines: ["Tries and failures must be whole numbers, and failures can't be more than tries."] };
    const allowed = p.failures === 0 ? "none" : String(p.failures);
    if (triesRun > p.tries)
      return { kind: "changed", headline: "NOT THE PLAN",
        lines: [`The plan was exactly ${p.tries} tries and ${triesRun} were run.`,
          `Extra tries after seeing the results make a pass easier than the plan said. Count only the first ${p.tries} tries, in the order they were run, and check those.`] };
    if (failuresSeen > p.failures)
      return { kind: "failed", headline: "FAILED, AS PLANNED",
        lines: [`${failuresSeen} failures in ${triesRun} tries. The plan allowed ${allowed}.`,
          `This test does not back ${trimPct(p.target)}%. Stopping once the pass was out of reach is fine.`,
          "To try again, file a new plan first. Don't add tries to this one."] };
    if (triesRun < p.tries)
      return { kind: "unfinished", headline: "NOT FINISHED",
        lines: [`${triesRun} of the planned ${p.tries} tries are done, with ${failuresSeen} ${failuresSeen === 1 ? "failure" : "failures"} so far.`,
          `Stopping here because it looks good breaks the plan: the ${trimPct(p.conf)}% only holds for all ${p.tries} tries.`,
          `Run the other ${p.tries - triesRun}.`] };
    const backs = HS.atLeast(triesRun - failuresSeen, triesRun, p.conf);
    return { kind: "passed", headline: "PASSED, AS PLANNED", backs,
      lines: [`${triesRun - failuresSeen} of ${triesRun} succeeded. The plan allowed ${allowed === "none" ? "no failures" : allowed + (p.failures === 1 ? " failure" : " failures")}.`,
        `You can claim at least ${HS.pctFloor(backs, p.target)} success, with ${trimPct(p.conf)}% confidence.`,
        `The number of tries and the pass mark were fixed first (fingerprint ${p.fingerprint}), so the claim holds as stated.`] };
  }

  const api = { sha256, makePlan, planText, encode, decode, planLink, issueLink, registryLink, passChance, judgeResult, MAX_FAILURES };
  if (typeof module !== "undefined") module.exports = api;
  root.HSPlan = api;
  if (typeof document === "undefined" || !document.getElementById("planText")) return;

  // ---------- the page ----------
  const $ = id => document.getElementById(id);
  let current = null;

  function show(plan) {
    current = plan;
    $("planText").textContent = plan.text;
    $("fingerprint").textContent = plan.fingerprint;
    $("needs").textContent = `${plan.tries} tries, ${plan.failures === 0 ? "with no failures" : "with at most " + plan.failures + (plan.failures === 1 ? " failure" : " failures")}.`;
    $("backs").textContent = HS.pctFloor(plan.backs, plan.target);
    const guess = Number($("guess").value) / 100;
    if (guess > 0 && guess < 1) {
      const chance = passChance(plan, guess);
      $("chance").hidden = false;
      $("chance").textContent = `If your robot really succeeds ${trimPct(guess)}% of the time, it passes this plan about ${Math.round(chance * 100)}% of the time.`
        + (chance < 0.5 && plan.failures < MAX_FAILURES ? " Allowing more failures means more tries, and a better chance for a good robot to pass." : "");
    } else $("chance").hidden = true;
    $("file").href = issueLink(plan);
    $("registry").href = registryLink;
    $("made").hidden = false;
    $("after").hidden = false;
    $("planTries").textContent = plan.tries;
    $("verdict").hidden = true;
    history.replaceState(null, "", "#p=" + encode(plan));
  }

  function fill(plan) {
    $("what").value = plan.what; $("target").value = trimPct(plan.target); $("failures").value = String(plan.failures);
    $("conf").value = String(plan.conf); $("excluded").value = plan.excluded; $("by").value = plan.by;
  }

  $("make").addEventListener("click", () => {
    const plan = makePlan({ what: $("what").value, target: Number($("target").value) / 100, failures: Number($("failures").value),
      conf: Number($("conf").value), excluded: $("excluded").value, by: $("by").value });
    $("problems").hidden = !plan.problems;
    if (plan.problems) { $("problems").textContent = plan.problems.join(" "); $("made").hidden = true; $("after").hidden = true; return; }
    show(plan);
    $("made").scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  });
  $("example").addEventListener("click", () => {
    fill({ what: "ACT policy, pick up the block and place it in the bin, SO-101", target: 0.9, failures: 1, conf: 0.95,
      excluded: "the block is knocked off the table before the arm moves", by: "" });
    $("make").click();
  });
  async function copy(text, into) {
    try { await navigator.clipboard.writeText(text); $(into).textContent = "Copied."; }
    catch (e) { $(into).textContent = text; }
  }
  $("copyPlan").addEventListener("click", () => current && copy(`${current.text}\nFingerprint: ${current.fingerprint}\n${planLink(current)}`, "copied"));
  $("copyLink").addEventListener("click", () => current && copy(planLink(current), "copied"));
  $("check").addEventListener("click", () => {
    if (!current) return;
    const v = judgeResult(current, $("ran").value === "" ? NaN : Number($("ran").value), $("failed").value === "" ? NaN : Number($("failed").value));
    $("verdict").hidden = false;
    $("verdict").className = "note verdictbox " + v.kind;
    $("verdictHead").textContent = v.headline;
    $("verdictLines").innerHTML = "";
    v.lines.forEach(line => { const p = document.createElement("p"); p.textContent = line; $("verdictLines").appendChild(p); });
  });

  const h = location.hash.match(/^#p=(.+)$/);
  if (h) { const plan = decode(h[1]); if (plan) { fill(plan); show(plan); } }
})(typeof window !== "undefined" ? window : globalThis);
