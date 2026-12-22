// howsure in the browser. A line-for-line port of howsure.py (same rules, same wording),
// checked against the Python on over 130,000 cases (every verdict, and whole ship reports character for character).
// Nothing here sends data anywhere: files are read and hashed on the visitor's own computer.
"use strict";
const HS = (() => {
  const VERSION = "0.8.1";
  const SHIP_CSS = "\n:root { --surface:#ffffff; --panel:#f6f6f4; --line:#deded9; --text:#191919; --muted:#666666;\n        --band:#2f6fd0; --good:#0aac23; --warning:#fbb315; --critical:#dc3c3d; }\n@media (prefers-color-scheme: dark) { :root { --surface:#191919; --panel:#232323; --line:#3a3a3a;\n        --text:#efefef; --muted:#9c9c9c; --band:#6ea0ee; } }\n@media print { :root { --surface:#ffffff; --panel:#f6f6f4; --line:#deded9; --text:#191919; --muted:#666666; --band:#2f6fd0; } }\n* { box-sizing: border-box; }\nbody { margin:0; background:var(--surface); color:var(--text);\n       font: 15px/1.45 system-ui, -apple-system, \"Segoe UI\", Roboto, Helvetica, Arial, sans-serif; }\nmain { max-width: 760px; margin: 0 auto; padding: 28px 24px 20px; }\nh1 { font-size: 22px; margin: 0 0 2px; }\nh2 { font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin: 22px 0 8px; }\n.meta { color: var(--muted); font-size: 13px; }\n.verdict { display:flex; gap:16px; align-items:center; margin-top:18px; padding:16px 18px;\n           background:var(--panel); border-left:8px solid var(--status); border-radius:6px; }\n.badge { flex:none; width:52px; height:52px; border-radius:50%; background:var(--status);\n         color:var(--onstatus); font-size:28px; font-weight:700; display:flex; align-items:center; justify-content:center; }\n.verdict b { display:block; font-size:34px; line-height:1.1; }\n.verdict span { display:block; margin-top:4px; }\n.tiles { display:grid; grid-template-columns: repeat(3, 1fr); gap:12px; }\n.tile { background:var(--panel); border-radius:6px; padding:12px 14px; }\n.tile small { display:block; color:var(--muted); font-size:12px; }\n.tile strong { display:block; font-size:26px; line-height:1.2; }\nsvg { display:block; width:100%; height:auto; margin-top:12px; }\nsvg text { fill: var(--text); font: 13px system-ui, -apple-system, \"Segoe UI\", Roboto, Helvetica, Arial, sans-serif; }\nsvg .quiet { fill: var(--muted); }\ntable { width:100%; border-collapse:collapse; font-size:14px; }\nth { text-align:left; vertical-align:bottom; font-weight:600; color:var(--muted); font-size:12px; padding:4px 18px 4px 0; border-bottom:1px solid var(--line); }\ntd { padding:5px 18px 5px 0; border-bottom:1px solid var(--line); vertical-align:top; }\ntd.num, th.num { text-align:right; font-variant-numeric: tabular-nums; white-space:nowrap; }\nul { margin:0; padding-left:20px; }\nh1 { overflow-wrap: anywhere; } td, li, .meta, .verdict span { overflow-wrap: break-word; }\n.pair { display:grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 0 28px; }\n.pair section { min-width:0; } .pair th.num { white-space:normal; } .pair td:last-child, .pair th:last-child { padding-right:0; }\n@media (max-width: 560px) { .tiles { grid-template-columns: 1fr; } td.num, th.num { white-space: normal; }\n  .verdict { flex-direction: column; align-items: flex-start; } .verdict b { font-size: 28px; } }\n.note { color:var(--muted); font-size:13px; margin:6px 0 0; }\n.note b { color:var(--text); }\nfooter { margin-top:22px; padding-top:10px; border-top:1px solid var(--line); color:var(--muted); font-size:12px; }\nfooter b { color:var(--text); }\n.audit { margin-top:6px; overflow-wrap:anywhere; }\n.audit code { font: inherit; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; color:var(--text); }\n@page { margin: 11mm; }\n@media print {\n  body { font-size: 12px; line-height: 1.38; -webkit-print-color-adjust: exact; print-color-adjust: exact; }\n  main { padding: 0; max-width: none; }\n  h1 { font-size: 19px; } h2 { margin: 8px 0 3px; }\n  .verdict { margin-top: 10px; padding: 10px 14px; } .verdict b { font-size: 27px; }\n  .badge { width: 42px; height: 42px; font-size: 23px; }\n  .tile { padding: 8px 12px; } .tile strong { font-size: 21px; }\n  svg { margin-top: 4px; max-width: 470px; } table { font-size: 12.5px; } td { padding: 2px 10px 2px 0; }\n  .note { font-size: 11.5px; margin-top: 3px; } footer { margin-top: 9px; padding-top: 6px; font-size: 10.5px; line-height: 1.3; }\n  .audit { margin-top: 3px; }\n  .pair { grid-template-columns: 1fr 1fr; }\n  .verdict, .tiles, table, ul, footer { break-inside: avoid; }\n}\n";
  const DISCLAIMER = "Tested under these conditions only. This is evidence about reliability, not a safety certification.";

  // ---------- numbers formatted exactly like Python ----------
  // Decimal digits worked out exactly from the stored binary number, so every figure prints as Python prints it.
  const F64 = new DataView(new ArrayBuffer(8));
  function decompose(a) { // a = m * 2^e for a >= 0, with m a whole number
    F64.setFloat64(0, a);
    const hi = F64.getUint32(0), lo = F64.getUint32(4), bits = (hi >>> 20) & 0x7ff;
    let m = (BigInt(hi & 0xfffff) << 32n) | BigInt(lo);
    if (bits === 0) return [m, -1074];
    return [m | (1n << 52n), bits - 1075];
  }
  function scaled(a, d) { // a * 10^d rounded to the nearest whole number, exact halves to the even one
    const [m, e] = decompose(a);
    let num = m, den = 1n;
    if (e >= 0) num <<= BigInt(e); else den <<= BigInt(-e);
    if (d >= 0) num *= 10n ** BigInt(d); else den *= 10n ** BigInt(-d);
    const q = num / den, twice = 2n * (num % den);
    return twice > den || (twice === den && (q & 1n)) ? q + 1n : q;
  }
  function fixedUp(v, d) { // v with d decimals, a half rounded up after the same tiny nudge as howsure.py: 56.25 -> "56.3"
    const [m, e] = decompose(v + 1e-9);
    let num = m, den = 1n;
    if (e >= 0) num <<= BigInt(e); else den <<= BigInt(-e);
    num *= 10n ** BigInt(d);
    const q = num / den;
    let t = (2n * (num % den) >= den ? q + 1n : q).toString();
    if (d > 0) { t = t.padStart(d + 1, "0"); t = t.slice(0, -d) + "." + t.slice(-d); }
    return t;
  }
  function fixed(v, d) { // f"{v:.{d}f}"
    let t = scaled(Math.abs(v), d).toString();
    if (d > 0) { t = t.padStart(d + 1, "0"); t = t.slice(0, -d) + "." + t.slice(-d); }
    return (v < 0 || Object.is(v, -0) ? "-" : "") + t;
  }
  function atLeastPow10(a, x) { // is a >= 10^x, exactly
    const [m, e] = decompose(a);
    let left = m, right = 1n;
    if (e >= 0) left <<= BigInt(e); else right <<= BigInt(-e);
    if (x >= 0) right *= 10n ** BigInt(x); else left *= 10n ** BigInt(-x);
    return left >= right;
  }
  function pyG(x, p = 6) { // f"{x:.{p}g}"
    if (x === 0) return Object.is(x, -0) ? "-0" : "0";
    const a = Math.abs(x), lim = 10n ** BigInt(p);
    let X = Math.floor(Math.log10(a));
    while (!atLeastPow10(a, X)) X--;
    while (atLeastPow10(a, X + 1)) X++;
    let digits = scaled(a, p - 1 - X);
    if (digits >= lim) { digits = lim / 10n; X++; }
    const ds = digits.toString();
    let t;
    if (X >= -4 && X < p) {
      const dec = p - 1 - X;
      t = ds.padStart(dec + 1, "0");
      if (dec > 0) t = strip0(t.slice(0, -dec) + "." + t.slice(-dec));
    } else {
      const mant = p > 1 ? strip0(ds[0] + "." + ds.slice(1)) : ds;
      t = `${mant}e${X < 0 ? "-" : "+"}${String(Math.abs(X)).padStart(2, "0")}`;
    }
    return (x < 0 ? "-" : "") + t;
  }
  const strip0 = t => t.replace(/0+$/, "").replace(/\.$/, "");
  function pct(x) {
    let text;
    for (const d of [1, 2, 3, 4, 5, 6]) {
      text = strip0(fixedUp(100 * x, d));
      if (!((text === "100" && x < 1) || (text === "0" && x > 0))) break;
    }
    return text + "%";
  }
  function pctFloor(x, keep) {
    let shown, d;
    for (d of [1, 2, 3, 4]) {
      const sc = 10 ** d;
      shown = Math.floor(x * 100 * sc + 1e-9) / sc;
      if (keep == null || x < keep || shown >= keep * 100 - 1e-12) break;
    }
    return strip0(fixed(shown, d)) + "%";
  }
  function pctCeil(x, keep) {
    let shown, d;
    for (d of [1, 2, 3, 4]) {
      const sc = 10 ** d;
      shown = Math.ceil(x * 100 * sc - 1e-9) / sc;
      if (keep == null || x > keep || shown <= keep * 100 + 1e-12) break;
    }
    return strip0(fixed(shown, d)) + "%";
  }
  function pyRound(x) { // Python round(): halves go to the even number
    const f = Math.floor(x), r = x - f;
    if (r > 0.5) return f + 1;
    if (r < 0.5) return f;
    return f % 2 === 0 ? f : f + 1;
  }
  const commas = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");

  // ---------- statistics ----------
  function invNorm(p) { // Wichura AS241, accurate to about 1e-16
    const q = p - 0.5;
    if (Math.abs(q) <= 0.425) {
      const r = 0.180625 - q * q;
      return q * (((((((2509.0809287301226727 * r + 33430.575583588128105) * r + 67265.770927008700853) * r + 45921.953931549871457) * r + 13731.693765509461125) * r + 1971.5909503065514427) * r + 133.14166789178437745) * r + 3.387132872796366608) /
        (((((((5226.495278852545925 * r + 28729.085735721942674) * r + 39307.89580009271061) * r + 21213.794301586595867) * r + 5394.1960214247511077) * r + 687.1870074920579083) * r + 42.313330701600911252) * r + 1);
    }
    let r = q < 0 ? p : 1 - p;
    r = Math.sqrt(-Math.log(r));
    let v;
    if (r <= 5) {
      r -= 1.6;
      v = (((((((0.00077454501427834140764 * r + 0.0227238449892691845833) * r + 0.24178072517745061177) * r + 1.27045825245236838258) * r + 3.64784832476320460504) * r + 5.7694972214606914055) * r + 4.6303378461565452959) * r + 1.42343711074968357734) /
        (((((((1.05075007164441684324e-9 * r + 0.0005475938084995344946) * r + 0.0151986665636164571966) * r + 0.14810397642748007459) * r + 0.68976733498510000455) * r + 1.6763848301838038494) * r + 2.05319162663775882187) * r + 1);
    } else {
      r -= 5;
      v = (((((((2.01033439929228813265e-7 * r + 2.71155556874348757815e-5) * r + 0.0012426609473880784386) * r + 0.026532189526576123093) * r + 0.29656057182850489123) * r + 1.7848265399172913358) * r + 5.4637849111641143699) * r + 6.6579046435011037772) /
        (((((((2.04426310338993978564e-15 * r + 1.4215117583164458887e-7) * r + 1.8463183175100546818e-5) * r + 0.0007868691311456132591) * r + 0.0148753612908506148525) * r + 0.13692988092273580531) * r + 0.59983220655588793769) * r + 1);
    }
    return q < 0 ? -v : v;
  }
  const zFor = conf => invNorm(0.5 + conf / 2);
  function successRange(s, n, conf = 0.95) {
    const z = zFor(conf), p = s / n, denom = 1 + z * z / n;
    const centre = (p + z * z / (2 * n)) / denom;
    const half = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom;
    return [Math.max(0, centre - half), Math.min(1, centre + half)];
  }

  // Do these tasks clearly have different success rates? Yes when two tasks' ranges don't overlap at all.
  // Each range is made stricter the more tasks there are, so a long list of small tasks doesn't trip it by luck.
  function tasksClearlyDiffer(counts, conf = 0.95) {
    if (counts.length < 2) return null;
    const strict = 1 - (1 - conf) / counts.length;
    let topOfWeakest = Infinity, bottomOfStrongest = -Infinity;
    for (const [s, n] of counts) {
      const [lo, hi] = successRange(s, n, strict);
      if (hi < topOfWeakest) topOfWeakest = hi;
      if (lo > bottomOfStrongest) bottomOfStrongest = lo;
    }
    return topOfWeakest < bottomOfStrongest ? [topOfWeakest, bottomOfStrongest] : null;
  }
  // The arithmetic below copies howsure.py step for step (whole-number binomials, the same order of
  // operations, Python's own way of adding floats), so a result that lands exactly on a bar falls the same side.
  function pySum(xs) { // Python 3.12+ sum(): compensated (Neumaier) addition
    if (!xs.length) return 0;
    let f = xs[0], c = 0;
    for (let i = 1; i < xs.length; i++) {
      const x = xs[i], t = f + x;
      c += Math.abs(f) >= Math.abs(x) ? (f - t) + x : (x - t) + f;
      f = t;
    }
    return c && Number.isFinite(c) ? f + c : f;
  }
  function fsum(xs) { // math.fsum: the exactly rounded sum (Shewchuk)
    const parts = [];
    for (let x of xs) {
      let i = 0;
      for (let y of parts) {
        if (Math.abs(x) < Math.abs(y)) [x, y] = [y, x];
        const hi = x + y, lo = y - (hi - x);
        if (lo !== 0) parts[i++] = lo;
        x = hi;
      }
      parts.length = i;
      parts.push(x);
    }
    let n = parts.length;
    if (n === 0) return 0;
    let hi = parts[--n], lo = 0;
    while (n > 0) {
      const x = hi, y = parts[--n];
      hi = x + y;
      const yr = hi - x;
      lo = y - yr;
      if (lo !== 0) break;
    }
    if (n > 0 && ((lo < 0 && parts[n - 1] < 0) || (lo > 0 && parts[n - 1] > 0))) {
      const y = lo * 2, x = hi + y, yr = x - hi;
      if (y === yr) hi = x;
    }
    return hi;
  }
  const ROWS = new Map();
  function combRow(n) { // every "n choose i" as an exact whole number
    let row = ROWS.get(n);
    if (!row) {
      row = [1n];
      for (let i = 0; i < n; i++) row.push(row[i] * BigInt(n - i) / BigInt(i + 1));
      if (ROWS.size > 400) ROWS.clear();
      ROWS.set(n, row);
    }
    return row;
  }
  const comb = (n, k) => (k < 0 || k > n ? 0n : combRow(n)[k]);
  const FROWS = new Map();
  function combRowFloat(n) {
    let row = FROWS.get(n);
    if (!row) { row = combRow(n).map(Number); if (FROWS.size > 400) FROWS.clear(); FROWS.set(n, row); }
    return row;
  }
  function bigDiv(num, den) { // one whole number divided by another, rounded once to the nearest float (Python's int / int)
    if (num === 0n) return 0;
    const shift = Math.max(0, den.toString(2).length - num.toString(2).length + 70);
    const scaled = num << BigInt(shift);
    let q = scaled / den;
    if (scaled % den !== 0n) q |= 1n; // a sticky bit, so the single rounding goes the right way
    let v = Number(q), left = shift;
    while (left > 0) { const step = Math.min(left, 1000); v *= 2 ** -step; left -= step; }
    return v;
  }
  function binomCdf(k, n, q) {
    if (k >= n) return 1;
    if (n <= 1000) {
      const row = combRowFloat(n), terms = [];
      for (let i = 0; i <= k; i++) terms.push(row[i] * q ** i * (1 - q) ** (n - i));
      return pySum(terms);
    }
    if (q <= 0) return 1;
    if (q >= 1) return 0;
    if (k > n / 2) return Math.max(0, 1 - binomCdf(n - k - 1, n, 1 - q));
    const step = Math.log(q) - Math.log(1 - q);
    let logTerm = n * Math.log(1 - q);
    const logs = [logTerm];
    for (let i = 0; i < k; i++) { logTerm += Math.log((n - i) / (i + 1)) + step; logs.push(logTerm); }
    const top = Math.max(...logs);
    return Math.min(1, Math.exp(top) * fsum(logs.map(v => Math.exp(v - top))));
  }
  function triesNeeded(target, failures = 0, conf = 0.95, limit = 1000000, start = 0) {
    const q = 1 - target, alpha = 1 - conf;
    if (failures === 0) return Math.ceil(Math.log(alpha) / Math.log(target));
    for (let n = Math.max(failures + 1, start); n <= limit; n++) if (binomCdf(failures, n, q) <= alpha) return n;
    return null;
  }
  function fisherTwoSided(as, an, bs, bn) {
    const ts = as + bs, tot = an + bn, den = comb(tot, ts);
    const prob = x => bigDiv(comb(an, x) * comb(bn, ts - x), den);
    const observed = prob(as), lo = Math.max(0, ts - bn), hi = Math.min(an, ts), keep = [];
    for (let x = lo; x <= hi; x++) { const v = prob(x); if (v <= observed * (1 + 1e-9)) keep.push(v); }
    return Math.min(1, pySum(keep));
  }
  function matchedLuck(onlyA, onlyB) { // exact McNemar
    const n = onlyA + onlyB;
    if (n === 0) return 1;
    const row = combRow(n), m = Math.min(onlyA, onlyB);
    let sum = 0n;
    for (let i = 0; i <= m; i++) sum += row[i];
    return Math.min(1, bigDiv(2n * sum, 1n << BigInt(n)));
  }
  const canClaim = (f, n, t, conf) => binomCdf(f, n, 1 - t) <= 1 - conf;
  function atLeast(s, n, conf = 0.95) {
    if (s === 0) return 0;
    const f = n - s, alpha = 1 - conf;
    let lo = 0, hi = 1;
    for (let i = 0; i < 60; i++) { const mid = (lo + hi) / 2; if (binomCdf(f, n, mid) <= alpha) hi = mid; else lo = mid; }
    return 1 - hi;
  }
  const atMost = (s, n, conf = 0.95) => 1 - atLeast(n - s, n, conf);
  function judge(s, n, t, conf = 0.95) {
    const a = 1 - conf;
    if (binomCdf(n - s, n, 1 - t) <= a) return "YES";
    if (binomCdf(s, n, t) <= a) return "NO";
    return "NOT YET";
  }
  const planWords = (tries, failures) => failures === 0 ? `${commas(tries)} tries with no failures` : `${commas(tries)} tries with at most ${failures} failure(s)`;
  function about(share) { // a chance in round numbers: "about 38%"
    if (share >= 0.995) return "over 99%";
    if (share < 0.005) return "under 1%";
    return `about ${pyRound(100 * share)}%`;
  }
  function easierPlan(target, rate, conf, want = 0.8, most = 5) { // the shortest plan with failures allowed that a robot at `rate` passes 80% of the time
    let tries = triesNeeded(target, 0, conf);
    if (tries > 1000) return null;
    for (let failures = 1; failures <= most; failures++) {
      tries = triesNeeded(target, failures, conf, 1000000, tries);
      if (chanceToPass(tries, failures, rate) >= want) return [tries, failures];
    }
    return null;
  }
  function passChanceLine(tries, allowed, target, web) { // said when a plan is made
    const better = target + (1 - target) / 2;
    return `A robot better than the target can still fail this plan: one that truly succeeds ${pct(better)} of the time ` +
      `passes it ${about(chanceToPass(tries, allowed, better))} of the time. Allowing more failures${web ? "" : " (--failures)"} gives a longer test that is easier to pass.`;
  }
  const NEW_TEST = "Adding tries to this one until it says YES is not safe: it makes a lucky YES too likely";
  function claimVerdict(s, n, t, conf) { // one sentence: can this robot claim at least the target?
    const fails = n - s, v = judge(s, n, t, conf);
    if (v === "YES") return `YES. ${fails} failure(s) in ${n} tries is enough to back up ${pct(t)}.`;
    if (v === "NO") return `NO. ${fails} failure(s) in ${n} tries: this robot is probably below ${pct(t)}.`;
    const Need = `To back up ${pct(t)}, run a new test: ${planWords(triesNeeded(t, 0, conf), 0)}. ${NEW_TEST}`;
    if (s / n >= t) return `NOT YET. ${fails} failure(s) in ${n} tries. ${Need}.`;
    return `NOT YET. ${fails} failure(s) in ${n} tries looks below ${pct(t)}, but that is too few tries to be sure. ${Need}.`;
  }
  function luck(p, alpha) {
    if (p < 0.0005) return "under 0.001";
    if (alpha != null && p < alpha && alpha <= Number(fixed(p, 3))) return (Math.floor(p * 1e4) / 1e4).toFixed(4);
    return fixed(p, 3);
  }
  function howOften(p, alpha) {
    if (p < 0.0005) return "under 0.1%";
    let share = pct(p);
    if (alpha != null && p < alpha && parseFloat(share.slice(0, -1)) >= 100 * alpha) share = (Math.floor(p * 1e4) / 100).toFixed(2) + "%";
    return share;
  }
  const gapLine = (p, alpha, ifSame = "they were equally good", gap = "a gap this big") =>
    `If ${ifSame}, ${gap} would still show up ${howOften(p, alpha)} of the time (p = ${luck(p, alpha)}).`;

  // ---------- the range / need / compare commands, same words as the terminal ----------
  function cmdRange(s, n, conf = 0.95) {
    const [lo, hi] = successRange(s, n, conf), out = [];
    out.push(`${s} of ${n} = ${pct(s / n)} measured`);
    out.push(`The real success rate is probably between ${pct(lo)} and ${pct(hi)} (${pct(conf)} confidence)`);
    if (hi - lo > 0.3) out.push("That range is wide. More tries would narrow it.");
    if (s === n) out.push(`No failures seen. That only proves the failure rate is probably below ${pct(1 - lo)}.`);
    return out;
  }
  function cmdNeed(target, failures = 0, conf = 0.95) {
    const n = triesNeeded(target, failures, conf);
    if (n === null) throw new Error("needs more than a million tries; lower the target");
    const allowed = failures === 0 ? "with no failures" : `with at most ${failures} failure(s)`;
    const out = [`To claim at least ${pct(target)} success (${pct(conf)} confidence),`, `you need ${n} tries ${allowed}.`];
    if (failures === 0) out.push(`Rule of thumb check: 3 / (1 - ${pyG(target)}) = ${fixed(3 / (1 - target), 0)}`);
    return { n, lines: out };
  }
  function chanceToPass(n, failures, trueRate) { // the chance a robot this good passes the plan
    return binomCdf(failures, n, 1 - trueRate);
  }
  function gapRange(as, an, bs, bn, conf = 0.95) { // A minus B with Newcombe's range, built from the two Wilson ranges
    const a = as / an, b = bs / bn, [alo, ahi] = successRange(as, an, conf), [blo, bhi] = successRange(bs, bn, conf), gap = a - b;
    return [gap, gap - Math.sqrt((a - alo) ** 2 + (bhi - b) ** 2), gap + Math.sqrt((ahi - a) ** 2 + (b - blo) ** 2)];
  }
  function matchedGapRange(onlyA, onlyB, n, conf = 0.95) { // A minus B for matched pairs (Agresti and Min's adjusted range)
    const z = invNorm(0.5 + conf / 2), b = onlyA + 0.5, c = onlyB + 0.5, m = n + 2;
    const mid = (b - c) / m, half = z * Math.sqrt((b + c) - (b - c) ** 2 / m) / m;
    return [(onlyA - onlyB) / n, Math.max(-1, mid - half), Math.min(1, mid + half)];
  }
  function points(x) { // a gap in percentage points, with its sign
    const text = pct(Math.abs(x)).slice(0, -1);
    return text === "0" ? "0" : (x < 0 ? "-" : "+") + text;
  }
  const gapSizeLine = (gap, low, high) => `Gap: A minus B = ${points(gap)} points  (probably ${points(low)} to ${points(high)})`;
  function cmdCompare(as, an, bs, bn, conf = 0.95) {
    const ar = as / an, br = bs / bn, p = fisherTwoSided(as, an, bs, bn);
    const [alo, ahi] = successRange(as, an, conf), [blo, bhi] = successRange(bs, bn, conf);
    const out = [`A: ${as} of ${an} = ${pct(ar)}  (probably ${pct(alo)} to ${pct(ahi)})`,
                 `B: ${bs} of ${bn} = ${pct(br)}  (probably ${pct(blo)} to ${pct(bhi)})`,
                 gapSizeLine(...gapRange(as, an, bs, bn, conf)),
                 gapLine(p, 1 - conf, "A and B were equally good")];
    let verdict;
    if (p < 1 - conf) {
      const better = ar > br ? "A" : "B";
      verdict = better;
      out.push(`Verdict: ${better} is better. Equally good policies would show a gap this big less than ${pct(1 - conf)} of the time.`);
    } else {
      verdict = "not sure";
      out.push("Verdict: not sure yet. The gap could be luck. Run more tries before claiming a difference.");
    }
    return { p, verdict, lines: out };
  }
  // ---------- planning a comparison: how many tries each before A and B can be told apart ----------
  function fisherCutoffs(n, alpha) { // cut[t]: the fewest successes the better one needs, out of t between them, for the gap to count as real
    const cut = new Array(2 * n + 1).fill(n + 1);
    for (let t = 0; t <= 2 * n; t++) {
      const top = Math.min(n, t), first = Math.floor(t / 2) + 1;
      if (first > top) continue;
      const weights = [];
      let w = 1;
      if (t % 2 === 0) { const x = t / 2; w = w * (n - x) * (t - x) / ((x + 1) * (n - t + x + 1)); }
      weights.push(w);
      for (let x = first; x < top; x++) { w = w * (n - x) * (t - x) / ((x + 1) * (n - t + x + 1)); weights.push(w); }
      let total = 0;
      for (let i = weights.length - 1; i >= 0; i--) total += weights[i];
      total = 2 * total + (t % 2 === 0 ? 1 : 0);
      let tail = 0;
      for (let i = weights.length - 1; i >= 0; i--) {
        tail += weights[i];
        if (2 * tail / total < alpha) cut[t] = first + i; else break;
      }
    }
    return cut;
  }
  function binomialWeights(n, p) { // the chance of each count 0..n, built up from the likeliest count
    const mode = Math.min(n, Math.trunc((n + 1) * p)), w = new Array(n + 1).fill(0), odds = p / (1 - p);
    w[mode] = 1;
    for (let k = mode; k < n; k++) w[k + 1] = w[k] * (n - k) / (k + 1) * odds;
    for (let k = mode; k > 0; k--) w[k - 1] = w[k] * k / (n - k + 1) / odds;
    let total = 0;
    for (const v of w) total += v;
    return w.map(v => v / total);
  }
  function chanceToTell(n, better, worse, conf = 0.95) { // how often n tries each finds the gap, if these are the true rates
    const cut = fisherCutoffs(n, 1 - conf), ac = binomialWeights(n, better), bc = binomialWeights(n, worse);
    let found = 0;
    for (let a = 1; a <= n; a++) {
      let row = 0;
      for (let b = 0; b < a; b++) if (a >= cut[a + b]) row += bc[b];
      found += ac[a] * row;
    }
    return found;
  }
  const EXACT_COMPARE_LIMIT = 400;
  function roundEstimate(n) { // an estimate keeps three figures: 1,601 -> 1,600
    const step = 10 ** Math.max(0, String(n).length - 3);
    return Math.floor((n + Math.floor(step / 2)) / step) * step;
  }
  function triesToCompare(rateA, rateB, conf = 0.95, chance = 0.8) { // [tries each, exact?, the chance at that many]
    for (const rate of [rateA, rateB]) if (!(rate > 0 && rate < 1)) throw new Error("Each rate needs to be between 0% and 100%, like 80 (use 99 for a robot that almost never fails).");
    if (!(chance >= 0.5 && chance < 1)) throw new Error("The chance of finding the gap needs to be between 50% and 100%.");
    if (rateA === rateB) throw new Error("The two rates are the same, so no number of tries can tell them apart.");
    const better = Math.max(rateA, rateB), worse = Math.min(rateA, rateB), gap = better - worse, mid = (better + worse) / 2;
    const za = invNorm(0.5 + conf / 2), zb = invNorm(chance);
    const rough = ((za * Math.sqrt(2 * mid * (1 - mid)) + zb * Math.sqrt(better * (1 - better) + worse * (1 - worse))) / gap) ** 2;
    const guess = rough / 4 * (1 + Math.sqrt(1 + 4 / (rough * gap))) ** 2;
    if (guess > EXACT_COMPARE_LIMIT) return [roundEstimate(Math.ceil(guess)), false, chance];
    const seen = new Map();
    const power = n => { if (!seen.has(n)) seen.set(n, n >= 2 ? chanceToTell(n, better, worse, conf) : 0); return seen.get(n); };
    let high = Math.max(2, Math.ceil(guess));
    while (power(high) < chance) {
      high = Math.ceil(high * 1.25) + 1;
      if (high > 2 * EXACT_COMPARE_LIMIT) return [roundEstimate(Math.ceil(guess)), false, chance];
    }
    let low = Math.floor(high / 2);
    while (low >= 2 && power(low) >= chance) { high = low; low = Math.floor(low / 2); }
    while (high - low > 1) { const middle = Math.floor((low + high) / 2); if (power(middle) >= chance) high = middle; else low = middle; }
    for (let i = 0; i < 8; i++) { if (high > 2 && power(high - 1) >= chance) high--; else break; }
    return [high, true, power(high)];
  }
  function cmdComparePlan(rateA, rateB, conf = 0.95, chance = 0.8) {
    const [n, exact] = triesToCompare(rateA, rateB, conf, chance), better = Math.max(rateA, rateB), worse = Math.min(rateA, rateB);
    const out = [`To tell ${pct(better)} from ${pct(worse)} (${pct(conf)} confidence),`,
      `you need about ${commas(n)} tries each (${commas(2 * n)} in all) to find the gap ${about(chance)} of the time.`], rows = [];
    if (exact) {
      out.push("", "Tries each   Chance the test finds the gap");
      for (const size of [10, 20, 40, 80, 160].filter(x => x < n).concat([n])) {
        const c = about(chanceToTell(size, better, worse, conf));
        rows.push([size, c]); out.push(`   ${padStart(commas(size), 7)}   ${c}`);
      }
    } else out.push("(Over 400 tries each, this is the textbook estimate, not an exact count.)");
    out.push("", "These are the tries you need if your guesses at the two rates are right. A smaller real gap needs more.",
      "If both policies can run the very same episodes (same seeds), matching them can settle it with fewer.");
    return { n, exact, rows, lines: out };
  }
  function cmdMatched(onlyA, onlyB, conf = 0.95, episodes = null) {
    const p = matchedLuck(onlyA, onlyB), n = onlyA + onlyB, out = [];
    out.push(`Episodes where only A succeeded: ${onlyA}. Only B: ${onlyB}. The episodes where both did the same carry no information about which is better.`);
    if (episodes) out.push(gapSizeLine(...matchedGapRange(onlyA, onlyB, episodes, conf)));
    out.push(gapLine(p, 1 - conf, "A and B were equally good", "a split this lopsided"));
    let verdict;
    if (n > 0 && p < 1 - conf) { verdict = onlyA > onlyB ? "A" : "B"; out.push(`Verdict: ${verdict} is better.`); }
    else { verdict = "not sure"; out.push("Verdict: not sure yet. Run more matched episodes before claiming a difference."); }
    return { p, verdict, lines: out };
  }

  // ---------- reading a CSV the way Python's csv.DictReader does ----------
  function separator(firstLine) { // comma, semicolon or tab: whichever the header line uses most
    let best = ",", most = 0;
    for (const mark of [",", ";", "\t"]) { const count = firstLine.split(mark).length - 1; if (count > most) { best = mark; most = count; } }
    return best;
  }
  function csvRecords(text, delimiter) {
    if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1); // utf-8-sig
    const D = delimiter || separator((text.match(/^[^\r\n]*(?:\r\n|\r|\n)?/) || [""])[0]);
    const lines = text.match(/[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$/g) || [];
    const records = [];
    let fields = [], field = "", state = "START_RECORD", fieldLen = 0;
    const save = () => { fields.push(field); field = ""; fieldLen = 0; };
    const add = c => { field += c; fieldLen++; };
    const EOL = null;
    function proc(c) {
      switch (state) {
        case "START_RECORD":
          if (c === EOL) return;
          if (c === "\n" || c === "\r") { state = "EAT_CRNL"; return; }
          state = "START_FIELD"; // fall through
        case "START_FIELD":
          if (c === "\n" || c === "\r" || c === EOL) { save(); state = c === EOL ? "START_RECORD" : "EAT_CRNL"; }
          else if (c === '"') state = "IN_QUOTED_FIELD";
          else if (c === D) save();
          else { add(c); state = "IN_FIELD"; }
          return;
        case "IN_FIELD":
          if (c === "\n" || c === "\r" || c === EOL) { save(); state = c === EOL ? "START_RECORD" : "EAT_CRNL"; }
          else if (c === D) { save(); state = "START_FIELD"; }
          else add(c);
          return;
        case "IN_QUOTED_FIELD":
          if (c === EOL) return;
          if (c === '"') state = "QUOTE_IN_QUOTED_FIELD";
          else add(c);
          return;
        case "QUOTE_IN_QUOTED_FIELD":
          if (c === '"') { add(c); state = "IN_QUOTED_FIELD"; }
          else if (c === D) { save(); state = "START_FIELD"; }
          else if (c === "\n" || c === "\r" || c === EOL) { save(); state = c === EOL ? "START_RECORD" : "EAT_CRNL"; }
          else { add(c); state = "IN_FIELD"; }
          return;
        case "EAT_CRNL":
          if (c === "\n" || c === "\r") return;
          if (c === EOL) { state = "START_RECORD"; return; }
          throw new Error("new-line character seen in unquoted field");
      }
    }
    let i = 0;
    while (i < lines.length) {
      fields = []; field = ""; fieldLen = 0; state = "START_RECORD";
      do {
        if (i >= lines.length) { // end of the file inside a record
          if (fieldLen !== 0 || state === "IN_QUOTED_FIELD") save();
          break;
        }
        for (const c of lines[i]) proc(c);
        proc(EOL);
        i++;
      } while (state !== "START_RECORD");
      records.push(fields);
    }
    return records;
  }
  function dictRows(text) {
    if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1);
    const delimiter = separator((text.match(/^[^\r\n]*(?:\r\n|\r|\n)?/) || [""])[0]), recs = csvRecords(text, delimiter);
    if (!recs.length || !recs[0].length) return { fieldnames: null, rows: [], delimiter };
    const fieldnames = recs[0], rows = [];
    for (const rec of recs.slice(1)) {
      if (rec.length === 0) continue;
      const d = new Map();
      fieldnames.forEach((h, j) => d.set(h, j < rec.length ? rec[j] : null));
      if (rec.length > fieldnames.length) d.set(null, rec.slice(fieldnames.length));
      rows.push(d);
    }
    return { fieldnames, rows, delimiter };
  }

  const BRAIN_COLS = ["brain", "policy", "model"], SUCCESS_COLS = ["success", "result", "outcome"];
  const REASON_COLS = ["reason", "first_failure", "failure"], SPOT_COLS = ["spot", "position", "start", "location"];
  const ORDER_COLS = ["run", "order", "try", "trial"];
  const YES = new Set(["1", "yes", "y", "true", "success", "pass", "ok"]), NO = new Set(["0", "no", "n", "false", "failure", "fail"]);
  const DRIFT_MIN_TRIES = 20;
  const PYWS = "[\\s\\u0085\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\x1c-\\x1f]";
  const STRIP_RE = new RegExp(`^${PYWS}+|${PYWS}+$`, "g"), WS_RE = new RegExp(`${PYWS}+`);
  const pyStrip = s => s.replace(STRIP_RE, "");

  function pickColumn(header, options) {
    const lowered = new Map();
    for (const h of header) lowered.set(pyStrip(h).toLowerCase(), h);
    for (const name of options) if (lowered.has(name)) return lowered.get(name);
    return null;
  }
  function splitReasons(cell) {
    const seen = new Set(), out = [];
    for (const part of cell.replace(/\|/g, ";").split(";")) {
      const name = part.split(WS_RE).filter(Boolean).join(" ");
      if (name && !seen.has(name.toLowerCase())) { seen.add(name.toLowerCase()); out.push(name); }
    }
    return out;
  }
  function countReasons(cells) {
    const counts = new Map(), spelling = new Map();
    let several = false;
    for (const cell of cells) {
      let names = splitReasons(cell);
      if (!names.length) names = ["(no reason given)"];
      several = several || names.length > 1;
      for (const name of names) {
        if (!spelling.has(name.toLowerCase())) spelling.set(name.toLowerCase(), name);
        const key = spelling.get(name.toLowerCase());
        counts.set(key, (counts.get(key) || 0) + 1);
      }
    }
    return [counts, several];
  }
  function readRows(text, name, blanks) {
    const { fieldnames, rows: raw } = dictRows(text);
    if (!fieldnames) throw new Error(`${name} is empty`);
    const brainCol = pickColumn(fieldnames, BRAIN_COLS), successCol = pickColumn(fieldnames, SUCCESS_COLS);
    const reasonCol = pickColumn(fieldnames, REASON_COLS), spotCol = pickColumn(fieldnames, SPOT_COLS);
    if (successCol === null) throw new Error(`${name} needs a column called one of: ${SUCCESS_COLS.join(", ")}`);
    const columns = new Set(fieldnames.filter(h => h).map(h => pyStrip(h).toLowerCase()));
    if (reasonCol) columns.add("reason");
    const rows = [];
    let lineNo = 1;
    for (const row of raw) {
      lineNo++;
      const get = c => (c === null ? null : row.get(c));
      const rawOk = pyStrip(get(successCol) || "").toLowerCase();
      if (rawOk === "") {
        if (blanks && [...row.values()].some(v => typeof v === "string" && pyStrip(v))) blanks.push([lineNo, (brainCol ? pyStrip(get(brainCol) || "") : "") || "all"]);
        continue;
      }
      if (!YES.has(rawOk) && !NO.has(rawOk)) throw new Error(`line ${lineNo}: '${get(successCol)}' is not a success value (use 1 or 0)`);
      const cells = new Map();
      for (const [k, v] of row) if (typeof v === "string") cells.set(pyStrip(k || "").toLowerCase(), pyStrip(v));
      rows.push({
        brain: (brainCol ? pyStrip(get(brainCol) || "") : "") || "all", ok: YES.has(rawOk),
        reason: reasonCol ? pyStrip(get(reasonCol) || "") : "", spot: spotCol ? pyStrip(get(spotCol) || "") : "",
        cells, line: lineNo,
      });
    }
    if (!rows.length) throw new Error(`${name} has no tries in it`);
    return [rows, columns];
  }
  function pyFloat(text) { // float() as Python reads a cell; NaN means "not a number"
    const t = pyStrip(text);
    const digits = "\\d(?:_?\\d)*";
    const re = new RegExp(`^[+-]?(?:(?:${digits})?\\.${digits}|${digits}\\.?)(?:[eE][+-]?${digits})?$`);
    if (re.test(t)) return Number(t.replace(/_/g, ""));
    const m = t.toLowerCase().match(/^([+-]?)(inf|infinity|nan)$/);
    if (m) return m[2] === "nan" ? "nan" : (m[1] === "-" ? -Infinity : Infinity);
    return NaN;
  }
  function inRunOrder(rows) {
    for (const col of ORDER_COLS) {
      const keys = [];
      let ok = true;
      for (const r of rows) {
        const v = pyFloat(r.cells.has(col) ? r.cells.get(col) : "");
        if (Number.isNaN(v)) { ok = false; break; }
        keys.push(v === "nan" ? NaN : v);
      }
      if (!ok) continue;
      if (keys.some((a, i) => i < keys.length - 1 && a > keys[i + 1])) {
        const idx = rows.map((_, i) => i).sort((a, b) => (keys[a] < keys[b] ? -1 : keys[a] > keys[b] ? 1 : 0) || a - b);
        return [idx.map(i => rows[i]), `the ${col} column`];
      }
      return [rows.slice(), `the ${col} column`];
    }
    return [rows.slice(), "the order of the rows in the file"];
  }
  function driftCheck(outcomes, conf = 0.95) {
    const n = outcomes.length;
    if (n < DRIFT_MIN_TRIES) return null;
    const half = Math.floor(n / 2);
    const a = outcomes.slice(0, half).filter(Boolean).length, b = outcomes.slice(half).filter(Boolean).length;
    const l = fisherTwoSided(a, half, b, n - half);
    return { first: [a, half], second: [b, n - half], luck: l, moved: l < 1 - conf };
  }
  function driftLine(d) {
    const [a, an] = d.first, [b, bn] = d.second, halves = `first half ${a} of ${an}, second half ${b} of ${bn}`;
    if (!d.moved) return `No sign the robot changed during the test (${halves}).`;
    const way = b / bn < a / an ? "dropped" : "rose";
    return `The success rate ${way} during the test: ${halves}. If nothing had changed, a gap this big would show up ` +
      `${howOften(d.luck)} of the time (p = ${luck(d.luck)}). Find out what changed before trusting the verdict.`;
  }
  function happened(raw, lineNo, column) {
    const t = pyStrip(raw).toLowerCase();
    if (t === "") return null;
    if (YES.has(t)) return true;
    if (NO.has(t)) return false;
    const v = pyFloat(t);
    if (Number.isNaN(v)) throw new Error(`line ${lineNo}: '${raw}' in column ${column} is not a yes/no value (use 1 or 0)`);
    return v === "nan" ? false : v > 0;
  }
  function countRare(rows, columns, name) {
    if (columns.has(name) && name !== "reason") {
      const seen = rows.map(r => happened(r.cells.has(name) ? r.cells.get(name) : "", r.line || 0, name));
      const rec = seen.filter(v => v !== null);
      if (!rec.length) throw new Error(`the ${name} column is empty. Put 1 or 0 in it for every try.`);
      return [rec.filter(Boolean).length, rec.length, "column"];
    }
    if (columns.has("reason")) return [rows.filter(r => splitReasons(r.reason).map(x => x.toLowerCase()).includes(name)).length, rows.length, "reason"];
    return null;
  }
  function parseRare(items) {
    const out = [];
    for (const item of items) {
      const at = item.indexOf("=");
      const name = pyStrip(at < 0 ? item : item.slice(0, at)).toLowerCase(), limit = at < 0 ? "" : item.slice(at + 1);
      if (!name) throw new Error("A rare failure needs a name, e.g. collision or collision=0.02");
      if (pyStrip(limit) === "") { out.push([name, null]); continue; }
      const lim = pyStrip(limit), raw = lim.endsWith("%") ? pyFloat(lim.slice(0, -1)) : pyFloat(lim);
      if (typeof raw !== "number" || Number.isNaN(raw)) throw new Error(`${item}: '${lim}' is not a number. Use e.g. ${name}=0.02 or ${name}=2%.`);
      const v = lim.endsWith("%") ? raw / 100 : raw;
      if (!(v > 0 && v < 1)) throw new Error(`${item}: the limit must be between 0 and 1, e.g. ${name}=0.02 or ${name}=2%`);
      out.push([name, v]);
    }
    if (new Set(out.map(x => x[0])).size !== out.length) throw new Error("The same rare failure is listed twice");
    return out;
  }

  function shipFacts(rows, columns, brain, target, conf, rare, unfinished = 0) {
    const n = rows.length, s = rows.filter(r => r.ok).length;
    const low = atLeast(s, n, conf), high = atMost(s, n, conf);
    let successVerdict = judge(s, n, target, conf);
    // A plan stopped part-way can't use the ordinary verdict, so it is judged by the any-time rule the step-by-step test stops on.
    if (unfinished) successVerdict = (n >= MIN_TRIES_TO_SETTLE ? settledAnyTime(s, n - s, target, earlyStopConfidence(conf)) : null) || "NOT YET";
    let settle = [];
    if (unfinished && successVerdict !== "NOT YET") settle.push(`Settled early, by the stopping rule that is safe to check after every try. The ${unfinished} planned tries left were not needed.`);
    else if (unfinished) {
      settle.push(`Finish the plan: ${unfinished} of ${n + unfinished} planned tries are still to run.`);
      settle.push("A plan stopped part-way has no verdict unless the any-time stopping rule (the one `howsure test` uses) has settled, and it has not.");
    } else if (successVerdict === "YES") settle.push(`Settled. This data backs up any target up to ${pctFloor(low)}.`);
    else if (successVerdict === "NO") {
      settle.push(`Settled. Even in the lucky case the true rate is under ${pct(target)}.`);
      settle.push(`The highest target this data could back up today is ${pctFloor(low)}.`);
    } else {
      const rate = s / n, fewest = triesNeeded(target, 0, conf), chance = chanceToPass(fewest, 0, rate);
      settle.push("Don't add tries to this test until it says YES: that makes a lucky YES too likely. Run a new, planned test instead.");
      let line = `Fewest tries: a new test of ${planWords(fewest, 0)}.`;
      if (target < rate && rate < 1) line += ` A robot truly at the measured ${pct(rate)} would pass that ${about(chance)} of the time.`;
      settle.push(line);
      if (rate === target) settle.push(`The measured rate sits exactly on the target. The robot has to do better than ${pct(target)} to ever prove it.`);
      else if (rate < target) settle.push(`The measured ${pct(rate)} is under the target, so a new test would most likely fail too. Improve the robot first.`);
      else if (rate < 1 && chance < 0.8) {
        const plan = easierPlan(target, rate, conf);
        settle.push(plan ? `For a better chance, allow failures: ${planWords(...plan)} would pass ${about(chanceToPass(...plan, rate))} of the time at that rate.`
          : "For a better chance of passing, plan a longer test that allows some failures.");
      }
    }
    const events = [], hints = [];
    for (const [name, limit] of rare) {
      const counted = countRare(rows, columns, name);
      if (counted === null) {
        hints.push(`No ${name} column and no failure reasons in this file, so nothing can be said about ${name}. Add a column called ${name} (1 or 0 per try).`);
        continue;
      }
      const [k, tries, source] = counted;
      const ev = { name, times: k, tries, source, limit, worst: atMost(k, tries, conf), verdict: null, settle: null };
      if (limit !== null) {
        ev.verdict = judge(tries - k, tries, 1 - limit, conf);
        if (source === "reason" && ev.verdict !== "NO") {
          ev.verdict = "NOT YET";
          ev.settle = `Counting ${name} from failure reasons can miss it, so this limit can't be met that way. Add a ${name} column (1 or 0 for every try) to settle it.`;
        } else if (ev.verdict === "NOT YET") {
          ev.settle = `A new test of ${commas(triesNeeded(1 - limit, 0, conf))} tries with no ${name} would back up this limit.`;
        }
      }
      if (source === "reason") hints.push(`${name} is counted from the failure reason, which only records what someone wrote down for a failed try. It can undercount. For a true count add a column called ${name} (1 or 0 per try).`);
      else if (tries < rows.length) hints.push(`${rows.length - tries} tries have no value in the ${name} column and are left out of its count.`);
      events.push(ev);
    }
    const limited = events.filter(e => e.verdict);
    if (limited.length) {
      settle = settle.map(l => `Success target: ${l}`);
      for (const e of limited) {
        if (e.verdict === "NOT YET") settle.push(`${e.name} limit: ${e.settle}`);
        else if (e.verdict === "NO") settle.push(`${e.name} limit: settled as NO. It happens too often for a ${pct(e.limit)} limit.`);
        else settle.push(`${e.name} limit: settled as YES.`);
      }
    }
    const verdicts = [successVerdict, ...events.filter(e => e.verdict).map(e => e.verdict)];
    const overall = verdicts.includes("NO") ? "NO" : verdicts.every(v => v === "YES") ? "YES" : "NOT YET";
    let why;
    const stopped = `Stopped at ${n} of ${n + unfinished} planned tries`;
    if (overall === "YES") {
      why = unfinished ? `${stopped}, because the stopping rule that is safe to check after every try had settled: the true success rate clears the ${pct(target)} target.`
        : `With ${pct(conf)} confidence the true success rate is at least ${pctFloor(low, target)}, which clears the ${pct(target)} target.`;
      if (verdicts.length > 1) why += " Every rare-failure limit is met too.";
    } else if (successVerdict === "NO" && unfinished) {
      why = `${stopped}, because the stopping rule that is safe to check after every try had settled: the true success rate is under the ${pct(target)} target.`;
    } else if (successVerdict === "NO") {
      why = `With ${pct(conf)} confidence the true success rate is at most ${pctCeil(high, target)}, which is under the ${pct(target)} target.`;
    } else if (overall === "NO") {
      const bad = events.find(e => e.verdict === "NO");
      why = `${bad.name} happened in ${bad.times} of ${bad.tries} tries, which is over the ${pct(bad.limit)} limit even in the lucky case.`;
    } else if (successVerdict === "NOT YET" && unfinished) {
      why = `${stopped}, before the plan was finished and before the early-stopping rule had settled. There is no verdict until the plan is finished.`;
    } else if (successVerdict === "NOT YET") {
      why = `The true success rate is at least ${pctFloor(low, target)} and at most ${pctCeil(high, target)} (each with ${pct(conf)} confidence). The ${pct(target)} target sits between the two, so these tests can't say yes or no yet.`;
    } else {
      const open = events.filter(e => e.verdict === "NOT YET"), names = open.map(e => e.name).join(", ");
      why = open.every(e => e.source === "reason")
        ? `The success target is met, but the limit on ${names} needs its own column: failure reasons alone can miss it.`
        : `The success target is met, but there are not enough tries yet to back up the limit on: ${names}.`;
    }
    let reasons = new Map(), several = false;
    if (rows.some(r => !r.ok && r.reason)) [reasons, several] = countReasons(rows.filter(r => !r.ok).map(r => r.reason));
    let drift = null;
    if (rows.length && "line" in rows[0]) {
      const [ordered, orderBy] = inRunOrder(rows);
      drift = driftCheck(ordered.map(r => r.ok), conf);
      if (drift) drift.order_by = orderBy;
    }
    const spots = new Map();
    for (const r of rows) if (r.spot) { const [a, b] = spots.get(r.spot) || [0, 0]; spots.set(r.spot, [a + (r.ok ? 1 : 0), b + 1]); }
    const cmpStr = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
    return {
      brain, tries: n, successes: s, target, confidence: conf, unfinished, low, high, success_verdict: successVerdict, verdict: overall, why,
      settle, events, hints, drift,
      reasons: [...reasons.entries()].sort((a, b) => b[1] - a[1] || cmpStr(a[0], b[0])), several_reasons: several,
      spots: spots.size >= 2 ? [...spots.entries()].filter(([, v]) => v[0] < v[1]).sort((a, b) => a[1][0] / a[1][1] - b[1][0] / b[1][1] || cmpStr(a[0], b[0])) : [],
      spot_count: spots.size, spot_word: columns.has("(tasks)") ? "task" : "spot",
    };
  }

  // ---------- the one-page report, the same HTML howsure.py writes ----------
  const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
  const STATUS_LOOK = { "YES": ["var(--good)", "#ffffff", "&#10003;"], "NOT YET": ["var(--warning)", "#0b0b0b", "?"], "NO": ["var(--critical)", "#ffffff", "&#10005;"] };
  function spotNote(f) {
    const shown = Math.min(f.spots.length, 5), failing = f.spots.length, tested = f.spot_count, word = f.spot_word, parts = [];
    if (failing > shown) parts.push(`${failing - shown} more ${word}s with failures are not shown.`);
    if (tested > failing) { const clean = tested - failing; parts.push(`The other ${clean} ${word}${clean !== 1 ? "s" : ""} succeeded every time.`); }
    parts.push(`Few tries per ${word}: use this to see where to look, not to prove anything.`);
    return parts.join(" ");
  }
  const f1 = v => fixed(v, 1);
  function rangePicture(f) {
    const width = 600, left = 12, right = 588, y = 46, span = right - left, x = r => left + span * r;
    const { low, high, target } = f, measured = f.successes / f.tries;
    const lowT = pctFloor(low, target), highT = pctCeil(high, target), bandW = Math.max(x(high) - x(low), 3);
    const tA = x(target) < 70 ? "start" : x(target) > width - 70 ? "end" : "middle";
    const lA = x(low) < width / 2 ? "start" : "end", hA = x(high) < width / 2 ? "start" : "end";
    const ticks = [0, 0.25, 0.5, 0.75, 1].map(t =>
      `<line x1="${f1(x(t))}" y1="${y + 15}" x2="${f1(x(t))}" y2="${y + 20}" stroke="var(--line)" stroke-width="1"/>` +
      `<text class="quiet" x="${f1(x(t))}" y="${y + 33}" text-anchor="${t === 0 ? "start" : t === 1 ? "end" : "middle"}">${Math.trunc(t * 100)}%</text>`).join("");
    const summary = `True success rate between ${lowT} and ${highT}; measured ${pct(measured)}; target ${pct(target)}.`;
    return `<svg viewBox="0 0 ${width} 122" role="img" aria-label="${esc(summary)}">` +
      `<rect x="${left}" y="${y}" width="${span}" height="14" rx="4" fill="var(--panel)" stroke="var(--line)"/>` +
      `<rect x="${f1(x(low))}" y="${y}" width="${f1(bandW)}" height="14" rx="4" fill="var(--band)">` +
      `<title>Where the true success rate could be: ${esc(lowT)} to ${esc(highT)}</title></rect>` +
      `<circle cx="${f1(x(measured))}" cy="${y + 7}" r="6" fill="var(--text)" stroke="var(--surface)" stroke-width="2">` +
      `<title>Measured: ${f.successes} of ${f.tries} = ${esc(pct(measured))}</title></circle>` +
      `<line x1="${f1(x(target))}" y1="${y - 12}" x2="${f1(x(target))}" y2="${y + 26}" stroke="var(--text)" stroke-width="2">` +
      `<title>Target: ${esc(pct(target))}</title></line>` +
      `<text x="${f1(x(target))}" y="${y - 18}" text-anchor="${tA}" font-weight="600">target ${esc(pct(target))}</text>` +
      ticks +
      `<text x="${f1(x(low))}" y="${y + 54}" text-anchor="${lA}">at least ${esc(lowT)}</text>` +
      `<text x="${f1(x(high))}" y="${y + 70}" text-anchor="${hA}">at most ${esc(highT)}</text>` +
      "</svg>" +
      '<p class="note">Band: where the true success rate could be. Dot: measured. Line: target. YES needs the whole band on or right of the line.</p>';
  }
  function shipPage(f, source, conditions, audit, today, targetFrom) {
    const conf = f.confidence, target = f.target, n = f.tries, s = f.successes;
    const [colour, onColour, mark] = STATUS_LOOK[f.verdict];
    const out = [
      "<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
      '<meta name="viewport" content="width=device-width, initial-scale=1">',
      `<title>Ship report: ${esc(f.brain)}</title>`, `<style>${SHIP_CSS}</style></head><body><main>`,
      `<h1>Ship report: ${esc(f.brain)}</h1>`,
      `<div class="meta">${esc(source)} &middot; ${f.unfinished ? `${n} of ${n + f.unfinished} planned tries run` : `${n} tries`} &middot; ${esc(today)} &middot; ${esc(pct(conf))} confidence</div>`,
      `<div class="meta">Conditions: ${conditions ? esc(conditions) : "not recorded"}</div>`,
      `<div class="meta">Target set by: ${targetFrom ? esc(targetFrom) : "not recorded"}</div>`,
      `<div class="verdict" style="--status:${colour}; --onstatus:${onColour}"><div class="badge" aria-hidden="true">${mark}</div>` +
      `<div><b>${esc(f.verdict)}</b><span>Target: at least ${esc(pct(target))} success. ${esc(f.why)}</span></div></div>`,
      `<p class="note"><b>${esc(DISCLAIMER)}</b></p>`,
    ];
    const missing = [["the test conditions", conditions], ["who set the target", targetFrom]].filter(x => !x[1]).map(x => x[0]);
    if (missing.length) out.push(`<p class="note">Not recorded: ${missing.join(" and ")}. Without ${missing.length > 1 ? "them" : "it"}, a reader can't tell what this verdict covers.</p>`);
    const d = f.drift;
    if (d && d.moved) out.push(`<p class="note"><b>Heads up: ${esc(driftLine(d))}</b> Order used: ${esc(d.order_by)}.</p>`);
    out.push("<h2>Success</h2>", '<div class="tiles">',
      `<div class="tile"><small>Measured</small><strong>${esc(pct(s / n))}</strong><small>${s} of ${n} tries</small></div>`,
      `<div class="tile"><small>True rate is at least</small><strong>${esc(pctFloor(f.low, target))}</strong><small>the unlucky case</small></div>`,
      `<div class="tile"><small>True rate is at most</small><strong>${esc(pctCeil(f.high, target))}</strong><small>the lucky case</small></div>`,
      "</div>", rangePicture(f));
    if (d && !d.moved) out.push(`<p class="note">${esc(driftLine(d))}</p>`);
    out.push("<h2>What would settle it</h2>", "<ul>" + f.settle.map(l => `<li>${esc(l)}</li>`).join("") + "</ul>");
    if (f.events.length || f.hints.length) out.push("<h2>Rare failures</h2>");
    if (f.events.length) {
      out.push('<table><tr><th>What</th><th class="num">Seen</th><th class="num">Could be as high as</th><th>Limit</th></tr>');
      for (const ev of f.events) {
        const limit = ev.limit === null ? "none set" : `at most ${pct(ev.limit)}: ${ev.verdict}`;
        out.push(`<tr><td>${esc(ev.name)}</td><td class="num">${ev.times} of ${ev.tries} = ${esc(pct(ev.times / ev.tries))}</td>` +
          `<td class="num">${esc(pctCeil(ev.worst))}</td><td>${esc(limit)}</td></tr>`);
      }
      out.push("</table>");
    }
    for (const h of f.hints) out.push(`<p class="note">${esc(h)}</p>`);
    out.push('<div class="pair">');
    if (f.reasons.length) {
      out.push(`<section><h2>Why it failed (${n - s} failed tries)</h2>`);
      const what = f.several_reasons ? "What went wrong" : "First thing that went wrong";
      out.push(`<table><tr><th>${what}</th><th class="num">Seen, of all tries</th><th class="num">Could be as high as</th></tr>`);
      for (const [reason, k] of f.reasons.slice(0, 5))
        out.push(`<tr><td>${esc(reason)}</td><td class="num">${k} of ${n} = ${esc(pct(k / n))}</td><td class="num">${esc(pctCeil(atMost(k, n, conf)))}</td></tr>`);
      out.push("</table>");
      if (f.reasons.length > 5) out.push(`<p class="note">${f.reasons.length - 5} less common reasons are not shown.</p>`);
      if (f.several_reasons) out.push(`<p class="note">Some tries list more than one reason, so the rows add up to more than the ${n - s} failed tries.</p>`);
      out.push("</section>");
    }
    if (f.spots.length) {
      out.push(`<section><h2>Weakest ${f.spot_word}s (${f.spot_count} tested)</h2>`);
      out.push(`<table><tr><th>${f.spot_word[0].toUpperCase() + f.spot_word.slice(1)}</th><th class="num">Succeeded</th></tr>`);
      for (const [spot, [a, b]] of f.spots.slice(0, 5)) out.push(`<tr><td>${esc(spot)}</td><td class="num">${a} of ${b} = ${esc(pct(a / b))}</td></tr>`);
      out.push("</table>", `<p class="note">${esc(spotNote(f))}</p>`, "</section>");
    }
    out.push("</div>");
    out.push("<footer>",
      `How to read it: YES means that even in the unlucky case the true rate clears the target. NO means that even in the ` +
      `lucky case it does not. NOT YET means the target is in between. Each bound is an exact ` +
      `one-sided binomial bound at ${esc(pct(conf))} confidence. It assumes every try had the same chance of success and no try ` +
      `affected another; where that is not true, the real range is wider. Made with howsure.`);
    if (audit) out.push(`<div class="audit">Audit: howsure ${esc(audit.version)} &middot; made ${esc(audit.made)} &middot; data file ` +
      `${esc(audit.file)}, SHA-256 starts ${esc(audit.fingerprint)} &middot; to check, run: <code>${esc(audit.command)}</code></div>`);
    out.push("</footer>", "</main></body></html>");
    return out.join("\n");
  }
  function shQuote(s) {
    if (!s) return "''";
    if (!/[^\w@%+=:,./-]/.test(s)) return s;
    return "'" + s.replace(/'/g, "'\"'\"'") + "'";
  }
  function shipCommand(file, target, conf, brain, rareItems) {
    const parts = ["python", "howsure.py"];
    if (conf !== 0.95) parts.push("--confidence", pyG(conf));
    parts.push("ship", file, "--target", pyG(target));
    if (brain) parts.push("--brain", brain);
    for (const item of rareItems || []) parts.push("--rare", item);
    return parts.map(shQuote).join(" ");
  }

  // the whole ship flow, as cmd_ship does it (minus the terminal printing)

  // ====================================================================================
  // Scores, lerobot-eval results, and the step-by-step test. Same rules and wording as howsure.py.
  // ====================================================================================
  const padEnd = (s, w) => s + " ".repeat(Math.max(0, w - [...s].length));
  const padStart = (s, w) => " ".repeat(Math.max(0, w - [...String(s)].length)) + s;
  const strLen = s => [...s].length;

  // ---------- Python's random.Random (Mersenne Twister), so a seed gives the same shuffle and resamples ----------
  class PyRandom {
    constructor(seed = 0) {
      this.mt = new Uint32Array(624); this.idx = 625;
      let n = BigInt(seed); if (n < 0n) n = -n;
      const key = [];
      if (n === 0n) key.push(0);
      while (n > 0n) { key.push(Number(n & 0xffffffffn)); n >>= 32n; }
      this.initByArray(key);
    }
    initGenrand(s) {
      const mt = this.mt; mt[0] = s >>> 0;
      for (let i = 1; i < 624; i++) mt[i] = (Math.imul(1812433253, mt[i - 1] ^ (mt[i - 1] >>> 30)) + i) >>> 0;
      this.idx = 624;
    }
    initByArray(key) {
      const mt = this.mt; this.initGenrand(19650218);
      let i = 1, j = 0;
      for (let k = Math.max(624, key.length); k; k--) {
        mt[i] = ((mt[i] ^ Math.imul(mt[i - 1] ^ (mt[i - 1] >>> 30), 1664525)) + key[j] + j) >>> 0;
        i++; j++;
        if (i >= 624) { mt[0] = mt[623]; i = 1; }
        if (j >= key.length) j = 0;
      }
      for (let k = 623; k; k--) {
        mt[i] = ((mt[i] ^ Math.imul(mt[i - 1] ^ (mt[i - 1] >>> 30), 1566083941)) - i) >>> 0;
        i++;
        if (i >= 624) { mt[0] = mt[623]; i = 1; }
      }
      mt[0] = 0x80000000;
    }
    next32() {
      const mt = this.mt;
      if (this.idx >= 624) {
        let k = 0, y;
        for (; k < 227; k++) { y = (mt[k] & 0x80000000) | (mt[k + 1] & 0x7fffffff); mt[k] = mt[k + 397] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0); }
        for (; k < 623; k++) { y = (mt[k] & 0x80000000) | (mt[k + 1] & 0x7fffffff); mt[k] = mt[k - 227] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0); }
        y = (mt[623] & 0x80000000) | (mt[0] & 0x7fffffff); mt[623] = mt[396] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0);
        this.idx = 0;
      }
      let y = mt[this.idx++];
      y ^= y >>> 11; y ^= (y << 7) & 0x9d2c5680; y ^= (y << 15) & 0xefc60000; y ^= y >>> 18;
      return y >>> 0;
    }
    randbelow(n) { // a whole number from 0 up to n - 1
      const k = 32 - Math.clz32(n);
      let r;
      do { r = this.next32() >>> (32 - k); } while (r >= n);
      return r;
    }
    shuffle(x) {
      for (let i = x.length - 1; i >= 1; i--) { const j = this.randbelow(i + 1); [x[i], x[j]] = [x[j], x[i]]; }
    }
    sample(population, k) {
      const n = population.length, result = new Array(k);
      let setsize = 21;
      if (k > 5) setsize += 4 ** Math.ceil(Math.log(k * 3) / Math.log(4));
      if (n <= setsize) {
        const pool = population.slice();
        for (let i = 0; i < k; i++) { const j = this.randbelow(n - i); result[i] = pool[j]; pool[j] = pool[n - i - 1]; }
      } else {
        const selected = new Set();
        for (let i = 0; i < k; i++) { let j = this.randbelow(n); while (selected.has(j)) j = this.randbelow(n); selected.add(j); result[i] = population[j]; }
      }
      return result;
    }
  }

  // ---------- scores: averages with ranges, when each try has a number ----------
  const SCORE_COLS = ["score", "reward", "return", "value", "distance", "time"];
  function readScores(text, name) {
    const { fieldnames, rows, delimiter } = dictRows(text);
    if (!fieldnames) throw new Error(`${name} is empty`);
    const brainCol = pickColumn(fieldnames, BRAIN_COLS), scoreCol = pickColumn(fieldnames, SCORE_COLS);
    if (scoreCol === null) throw new Error(`${name} needs a column called one of: ${SCORE_COLS.join(", ")}`);
    const groups = new Map();
    let lineNo = 1;
    for (const row of rows) {
      lineNo++;
      const cell = row.get(scoreCol), raw = pyStrip(typeof cell === "string" ? cell : "");
      if (raw === "") continue;
      const v = pyFloat(delimiter !== "," && raw.includes(",") && !raw.includes(".") ? raw.split(",").join(".") : raw); // 0,85
      if (typeof v !== "number" && v !== "nan") throw new Error(`line ${lineNo}: '${raw}' is not a number`);
      if (Number.isNaN(v)) throw new Error(`line ${lineNo}: '${raw}' is not a number`);
      if (v === "nan" || !Number.isFinite(v)) throw new Error(`line ${lineNo}: '${raw}' is not a usable number`);
      const bc = brainCol ? row.get(brainCol) : null;
      const brain = (typeof bc === "string" ? pyStrip(bc) : "") || "all";
      if (!groups.has(brain)) groups.set(brain, []);
      groups.get(brain).push(v);
    }
    if (!groups.size) throw new Error(`${name} has no tries in it`);
    return groups;
  }
  const mean = xs => pySum(xs) / xs.length;
  function percentile(sorted, q) {
    const pos = q * (sorted.length - 1), lo = Math.floor(pos), hi = Math.min(lo + 1, sorted.length - 1);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
  }
  const draw = (xs, rng) => { const n = xs.length, out = new Array(n); for (let i = 0; i < n; i++) out[i] = xs[rng.randbelow(n)]; return out; };
  const byNumber = (a, b) => a - b;
  function averageRange(xs, conf, rng, resamples = 10000) {
    if (xs.length < 2) throw new Error("need at least 2 tries to give a range");
    const means = new Float64Array(resamples);
    for (let r = 0; r < resamples; r++) means[r] = mean(draw(xs, rng));
    means.sort();
    const alpha = 1 - conf;
    return [percentile(means, alpha / 2), percentile(means, 1 - alpha / 2)];
  }
  function differenceRange(a, b, conf, rng, resamples = 10000) {
    const diffs = new Float64Array(resamples);
    for (let r = 0; r < resamples; r++) { const ma = mean(draw(a, rng)); diffs[r] = ma - mean(draw(b, rng)); }
    diffs.sort();
    const alpha = 1 - conf;
    return [percentile(diffs, alpha / 2), percentile(diffs, 1 - alpha / 2)];
  }
  function permutationP(a, b, rng, resamples = 10000, exactLimit = 100000) {
    const pooled = a.concat(b), na = a.length, nb = b.length, total = pySum(pooled);
    const observed = Math.abs(mean(a) - mean(b)), tol = 1e-9 * Math.max(1, observed);
    const gap = aSum => Math.abs(aSum / na - (total - aSum) / nb);
    if (comb(pooled.length, na) <= BigInt(exactLimit)) { // few enough ways to split the tries: check every one
      const n = pooled.length, idx = Array.from({ length: na }, (_, i) => i), pick = new Array(na);
      let hits = 0, count = 0;
      for (;;) {
        for (let i = 0; i < na; i++) pick[i] = pooled[idx[i]];
        count++;
        if (gap(pySum(pick)) >= observed - tol) hits++;
        let i = na - 1;
        while (i >= 0 && idx[i] === i + n - na) i--;
        if (i < 0) break;
        idx[i]++;
        for (let j = i + 1; j < na; j++) idx[j] = idx[j - 1] + 1;
      }
      return hits / count;
    }
    let hits = 0;
    for (let r = 0; r < resamples; r++) if (gap(pySum(rng.sample(pooled, na))) >= observed - tol) hits++;
    return (hits + 1) / (resamples + 1);
  }
  function smallestP(na, nb) { // the smallest chance the shuffle test can ever give
    return (na === nb ? 2 : 1) / Number(comb(na + nb, na));
  }
  function triesEachToSettle(conf) { let n = 2; while (smallestP(n, n) >= 1 - conf) n++; return n; }
  function num(x) { // a readable number: 12.35, 0.0123, 1,250
    if (Math.abs(x) >= 1000) return fixed(x, 0).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    if (Math.abs(x) >= 1 || x === 0) return strip0(fixed(x, 2));
    return pyG(x, 3);
  }
  function cmdScores(text, name, conf = 0.95, seed = 0, lowerIsBetter = false) {
    const groups = readScores(text, name), rng = new PyRandom(seed), sign = lowerIsBetter ? -1 : 1;
    const ranked = [...groups.entries()].map(kv => [kv, sign * mean(kv[1])]).sort((x, y) => y[1] - x[1]).map(x => x[0]);
    let total = 0;
    for (const xs of groups.values()) total += xs.length;
    const out = [`SCORES: ${name}  (${total} tries, ${pct(conf)} confidence, ${lowerIsBetter ? "lower" : "higher"} is better)`, "", "1. Average score per policy"];
    const width = Math.max(...[...groups.keys()].map(strLen));
    for (const [brain, xs] of ranked) {
      if (xs.length < 2) { out.push(`   ${padEnd(brain, width)}  ${padStart(xs.length, 4)} try    average ${padStart(num(mean(xs)), 8)}   (need 2+ tries for a range)`); continue; }
      const [lo, hi] = averageRange(xs, conf, rng);
      const flag = xs.length < 10 ? "  <- under 10 tries, range is likely too narrow" : "";
      out.push(`   ${padEnd(brain, width)}  ${padStart(xs.length, 4)} tries  average ${padStart(num(mean(xs)), 8)}   probably ${num(lo)} to ${num(hi)}${flag}`);
    }
    let verdict = null;
    if (ranked.length >= 2 && ranked[0][1].length >= 2 && ranked[1][1].length >= 2) {
      const [a, xa] = ranked[0], [b, xb] = ranked[1];
      const [lo, hi] = differenceRange(xa, xb, conf, rng), p = permutationP(xa, xb, rng);
      out.push("", `2. Is the top policy really the best?  ${a} vs ${b}`,
        `   Gap in averages: ${num(mean(xa) - mean(xb))}  (probably ${num(lo)} to ${num(hi)})`,
        `   ${gapLine(p, 1 - conf, "they were equally good", "a gap in averages this big")}`);
      if (p < 1 - conf) { verdict = `${a} is better than ${b}.`; out.push(`   Verdict: ${verdict}`); }
      else { verdict = `not sure yet. ${a} and ${b} could be equally good. Run more tries.`; out.push(`   Verdict: ${verdict}`); }
      const floor = smallestP(xa.length, xb.length);
      if (floor >= 1 - conf) {
        const have = xa.length === xb.length ? `${xa.length} tries each` : `${xa.length} and ${xb.length} tries`;
        out.push(`   With only ${have}, even a gap with no overlap shows up ${pct(floor)} of the time by chance,`,
          `   so this test can't settle it. Run at least ${triesEachToSettle(conf)} tries of each.`);
      }
    }
    return { lines: out, verdict, total };
  }

  // ---------- lerobot-eval results ----------
  const NONFINITE = "\u0000nonfinite";
  const isDict = v => v !== null && typeof v === "object" && !Array.isArray(v);
  function parseJsonLoose(text) {
    if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1);
    try { return JSON.parse(text); } catch (e) { /* Python's json also reads NaN and Infinity: mark them and try again */ }
    let out = "", i = 0, inStr = false;
    while (i < text.length) {
      const c = text[i];
      if (inStr) {
        out += c;
        if (c === "\\") { out += text[i + 1] || ""; i += 2; continue; }
        if (c === '"') inStr = false;
        i++; continue;
      }
      if (c === '"') { inStr = true; out += c; i++; continue; }
      const m = /^(-?Infinity|NaN)/.exec(text.slice(i, i + 9));
      if (m) { out += JSON.stringify(NONFINITE); i += m[1].length; continue; }
      out += c; i++;
    }
    return JSON.parse(out);
  }
  function pyBool(v) {
    if (v === null || v === undefined) return false;
    if (typeof v === "boolean") return v;
    if (typeof v === "number") return v !== 0;
    if (typeof v === "string") return v.length > 0;
    if (Array.isArray(v)) return v.length > 0;
    return Object.keys(v).length > 0;
  }
  const pyStrJ = v => v === null ? "None" : v === true ? "True" : v === false ? "False" : typeof v === "string" ? v : typeof v === "number" ? String(v) : JSON.stringify(v);
  const rewardOf = v => (typeof v === "number" && Number.isFinite(v) ? v : null);
  function readLerobot(infoText, name, descText) {
    let info;
    try { info = parseJsonLoose(infoText); } catch (e) { throw new Error(`${name} is not valid JSON`); }
    if (!isDict(info)) throw new Error(`${name} does not look like a lerobot-eval result`);
    const odd = () => new Error(`${name} does not look like a lerobot-eval result (an episode has no success value)`);
    const episodes = [];
    if (Array.isArray(info.per_task)) {
      for (const entry of info.per_task) {
        if (!isDict(entry)) throw new Error(`${name} does not look like a lerobot-eval result`);
        const task = `${pyStrJ("task_group" in entry ? entry.task_group : "task")}_${pyStrJ("task_id" in entry ? entry.task_id : 0)}`;
        const metrics = pyBool(entry.metrics) && isDict(entry.metrics) ? entry.metrics : {};
        if (pyBool(metrics.per_episode)) {
          for (const ep of metrics.per_episode) {
            if (!isDict(ep) || !("success" in ep)) throw odd();
            episodes.push([task, pyBool(ep.success), rewardOf(ep.sum_reward), "seed" in ep ? ep.seed : null]);
          }
        } else {
          const rewards = pyBool(metrics.sum_rewards) ? metrics.sum_rewards : [];
          (pyBool(metrics.successes) ? metrics.successes : []).forEach((ok, i) => episodes.push([task, pyBool(ok), i < rewards.length ? rewardOf(rewards[i]) : null, null]));
        }
      }
    } else if (Array.isArray(info.per_episode)) {
      for (const ep of info.per_episode) {
        if (!isDict(ep) || !("success" in ep)) throw odd();
        episodes.push(["all", pyBool(ep.success), rewardOf(ep.sum_reward), "seed" in ep ? ep.seed : null]);
      }
    } else throw new Error(`${name} does not look like a lerobot-eval result (no per_task or per_episode in it)`);
    if (!episodes.length) throw new Error(`${name} has no episodes in it`);
    const taskText = new Map();
    if (descText) {
      try { const loaded = parseJsonLoose(descText); if (isDict(loaded)) for (const k of Object.keys(loaded)) taskText.set(k, pyStrJ(loaded[k])); }
      catch (e) { /* the descriptions are a nice extra, never a reason to fail */ }
    }
    return [episodes, taskText];
  }
  function matchBySeed(a, b) {
    const keyed = episodes => {
      const out = new Map();
      for (const [task, ok, , seed] of episodes) {
        const usable = (typeof seed === "number" && Number.isInteger(seed)) || (typeof seed === "string" && seed !== NONFINITE);
        const key = JSON.stringify([task, seed]);
        if (!usable || out.has(key)) return null; // no seed saved, or a seed used twice: can't match one to one
        out.set(key, ok);
      }
      return out;
    };
    const ka = keyed(a), kb = keyed(b);
    if (ka === null || kb === null) return [null, 0];
    const shared = [...ka.keys()].filter(k => kb.has(k));
    if (shared.length === ka.size && shared.length === kb.size) return [shared.map(k => [ka.get(k), kb.get(k)]), shared.length];
    return [null, shared.length];
  }
  function taskOrder(task) {
    const at = task.lastIndexOf("_"), head = at < 0 ? "" : task.slice(0, at), tail = at < 0 ? task : task.slice(at + 1);
    return /^\d+$/.test(tail) ? [head, Number(tail)] : [task, 0];
  }
  const cmpStr = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const cmpOrder = (a, b) => cmpStr(a[0], b[0]) || a[1] - b[1];
  // runs: [{ name, episodes, taskText }] with a different name each. The same lines `howsure.py lerobot` prints.
  function cmdLerobot(runs, conf = 0.95, target = null, allTasks = false) {
    const names = runs.map(r => r.name);
    if (new Set(names).size !== names.length) throw new Error("the same run is listed twice");
    const taskText = new Map();
    for (const r of runs) for (const [k, v] of r.taskText || []) taskText.set(k, v);
    const width = Math.max(...names.map(strLen)), multi = runs.length > 1;
    const count = eps => [eps.filter(e => e[1]).length, eps.length];
    const perTask = eps => { const out = new Map(); for (const [task, ok] of eps) { const [s, n] = out.get(task) || [0, 0]; out.set(task, [s + (ok ? 1 : 0), n + 1]); } return out; };
    const describe = task => { const cp = [...(taskText.get(task) || "")]; if (!cp.length) return ""; return "   " + (cp.length > 60 ? cp.slice(0, 57).join("").replace(new RegExp(`${PYWS}+$`), "") + "..." : cp.join("")); };
    const rate = eps => { const [s, n] = count(eps); return s / n; };
    const ranked = runs.map(r => [r.name, r.episodes]).sort((x, y) => rate(y[1]) - rate(x[1]));
    let total = 0;
    for (const r of runs) total += r.episodes.length;
    const what = multi ? `${runs.length} runs, ${total} episodes` : `${total} episodes`;
    const title = multi ? ranked.map(r => r[0]).join(" vs ") : runs[0].name;
    const out = [`LEROBOT EVAL: ${title}  (${what}, ${pct(conf)} confidence)`, "", "1. Overall success" + (multi ? " per run" : "")];
    for (const [name, eps] of ranked) {
      const [s, n] = count(eps), [lo, hi] = successRange(s, n, conf), flag = n < 20 ? "  <- under 20 episodes, treat with care" : "";
      if (multi) out.push(`   ${padEnd(name, width)}  ${padStart(s, 4)} of ${padEnd(String(n), 4)} = ${padStart(pct(s / n), 6)}   probably ${pct(lo)} to ${pct(hi)}${flag}`);
      else out.push(`   ${s} of ${n} = ${pct(s / n)}   probably ${pct(lo)} to ${pct(hi)}${flag}`);
    }
    let section = 2, verdict = null;
    if (ranked.length >= 2) {
      const [a, ea] = ranked[0], [b, eb] = ranked[1], [as, an] = count(ea), [bs, bn] = count(eb);
      const unmatchedP = fisherTwoSided(as, an, bs, bn), [pairs, linedUp] = matchBySeed(ea, eb);
      out.push("", `${section}. Is the top run really the best?  ${a} vs ${b}`);
      section++;
      let p;
      if (pairs !== null) {
        const both = pairs.filter(([x, y]) => x && y).length, neither = pairs.filter(([x, y]) => !x && !y).length;
        const onlyA = pairs.filter(([x, y]) => x && !y).length, onlyB = pairs.filter(([x, y]) => y && !x).length;
        p = matchedLuck(onlyA, onlyB);
        out.push(`   Both runs used the same ${pairs.length} seeds, so each episode is compared with its twin.`,
          `   Both succeeded: ${both}    Both failed: ${neither}`,
          `   Only ${a} succeeded: ${onlyA}    Only ${b} succeeded: ${onlyB}`,
          `   ${gapLine(p, 1 - conf)}  (matched episodes)`,
          `   Ignoring the matching, p would be ${luck(unmatchedP, 1 - conf)}.`);
      } else {
        p = unmatchedP;
        out.push(`   ${gapLine(p, 1 - conf)}`);
        if (linedUp) out.push(`   (Only ${linedUp} episodes share a task and seed, so they can't be matched one to one.)`);
        else out.push("   (The runs don't share seeds, so episodes can't be matched one to one.", "    Tip: run lerobot-eval with the same --seed for both and the test gets sharper.)");
      }
      if (as / an === bs / bn) verdict = `no gap at all. ${a} and ${b} scored the same.`;
      else if (p < 1 - conf) verdict = `${a} is better than ${b}.`;
      else verdict = `not sure yet. ${a} and ${b} could be equally good. Run more episodes.`;
      out.push(`   Verdict: ${verdict}`);
    }
    const tasksPerRun = new Map(runs.map(r => [r.name, perTask(r.episodes)]));
    if (ranked.length === 1) {
      const tasks = tasksPerRun.get(ranked[0][0]);
      if (tasks.size >= 2) {
        const rows = [...tasks.entries()].sort((x, y) => x[1][0] / x[1][1] - y[1][0] / y[1][1] || cmpOrder(taskOrder(x[0]), taskOrder(y[0])));
        const shown = allTasks ? rows : rows.slice(0, 15);
        out.push("", `${section}. Success per task  (${tasks.size} tasks, lowest first)`);
        section++;
        const tw = Math.max(...shown.map(r => strLen(r[0])));
        for (const [task, [s, n]] of shown) {
          const [lo, hi] = successRange(s, n, conf);
          out.push(`   ${padEnd(task, tw)}  ${padStart(s, 3)} of ${padEnd(String(n), 3)} = ${padStart(pct(s / n), 6)}   probably ${pct(lo)} to ${pct(hi)}${describe(task)}`);
        }
        if (shown.length < rows.length) out.push(`   ... and ${rows.length - shown.length} more tasks doing better. Tick "show every task" to see them.`);
        if (Math.min(...[...tasks.values()].map(v => v[1])) < 20) out.push("   (Few episodes per task, so these ranges are wide: use them to find weak tasks, not to prove anything.)");
        const differ = tasksClearlyDiffer([...tasks.values()], conf);
        if (differ) {
          const allTries = [...tasks.values()].reduce((t, v) => t + v[1], 0);
          out.push(`   These tasks clearly differ: the weakest succeeds at most ${pct(differ[0])} of the time, the strongest at least ${pct(differ[1])}.`,
            "   So the range in section 1 only describes this mix of tasks. For a task you haven't tested,",
            `   you have ${tasks.size} tasks of evidence, not ${allTries} separate tries.`);
        }
      }
    } else {
      const a = ranked[0][0], b = ranked[1][0], ta = tasksPerRun.get(a), tb = tasksPerRun.get(b);
      const shared = [...ta.keys()].filter(t => tb.has(t));
      if (shared.length >= 2) {
        const gap = t => ta.get(t)[0] / ta.get(t)[1] - tb.get(t)[0] / tb.get(t)[1];
        const rows = shared.slice().sort((x, y) => Math.abs(gap(y)) - Math.abs(gap(x)) || cmpOrder(taskOrder(x), taskOrder(y)));
        const shown = allTasks ? rows : rows.slice(0, 15);
        out.push("", `${section}. Where they differ  (${shared.length} tasks, biggest gaps first)`);
        section++;
        const tw = Math.max(...shown.concat(["task"]).map(strLen)), cw = Math.max(strLen(a), strLen(b), 9);
        out.push(`   ${padEnd("task", tw)}  ${padEnd(a, cw)}  ${padEnd(b, cw)}  gap`);
        for (const task of shown) {
          const ca = `${ta.get(task)[0]} of ${ta.get(task)[1]}`, cb = `${tb.get(task)[0]} of ${tb.get(task)[1]}`, points = pyRound(100 * gap(task));
          out.push(`   ${padEnd(task, tw)}  ${padEnd(ca, cw)}  ${padEnd(cb, cw)}  ${points >= 0 ? "+" : ""}${points === 0 ? 0 : points} points${describe(task)}`);
        }
        if (shown.length < rows.length) out.push(`   ... and ${rows.length - shown.length} more tasks with smaller gaps. Tick "show every task" to see them.`);
        out.push("   (Per-task counts are small, so a single gap here can easily be luck: use them to see where to look.)");
        if (shared.length < Math.max(ta.size, tb.size)) out.push(`   (The runs don't cover the same tasks: only the ${shared.length} they share are listed.)`);
      }
    }
    if (target !== null) {
      if (!(target > 0 && target < 1)) throw new Error("The target must be between 0% and 100%, e.g. 90");
      out.push("", `${section}. Can you claim at least ${pct(target)} success? (${pct(conf)} confidence)`);
      for (const [name, eps] of ranked) { const [s, n] = count(eps); out.push(`   ${multi ? padEnd(name, width) + "  " : ""}${claimVerdict(s, n, target, conf)}`); }
    }
    return { lines: out, verdict };
  }
  function lerobotRows(episodes, runName) { // the rows a ship report is made from
    const tasks = new Set(episodes.map(e => e[0]));
    const rows = episodes.map(([task, ok]) => ({ brain: runName, ok, reason: "", spot: tasks.size > 1 ? task : "", cells: new Map() }));
    return [rows, tasks.size > 1 ? new Set(["(tasks)"]) : new Set()];
  }

  // ---------- planning a test and running it one try at a time ----------
  const MIN_TRIES_TO_SETTLE = 10;
  const REASONS = ["missed_grasp", "near_miss", "dropped", "wrong_place", "stuck_or_timeout", "collision", "other"];
  const PLAN_FIELDS = ["run", "brain", "spot", "success", "reason", "notes"];
  const SPOT_GROUPS = { training: [1, 2, 3, 4, 5, 6, 7, 8, 9].map(i => "T" + i), between: [1, 2, 3, 4].map(i => "I" + i), outside: [1, 2, 3].map(i => "E" + i) };
  SPOT_GROUPS.all = SPOT_GROUPS.training.concat(SPOT_GROUPS.between, SPOT_GROUPS.outside);
  const parseList = text => text.split(",").map(pyStrip).filter(Boolean);
  function resolveSpots(text) {
    const group = SPOT_GROUPS[text.toLowerCase()], spots = Object.prototype.hasOwnProperty.call(SPOT_GROUPS, text.toLowerCase()) && group ? group : parseList(text);
    if (!spots.length) throw new Error("Spots needs a group (training, between, outside, all) or a list like T1,T2,T3");
    if (new Set(spots).size !== spots.length) throw new Error("The same spot is listed twice");
    return spots;
  }
  function makePlan(target, failures, conf, spots, brains, seed) {
    const needed = triesNeeded(target, failures, conf);
    if (needed === null) throw new Error("needs more than a million tries; lower the target");
    const perSpot = Math.ceil(needed / spots.length), total = perSpot * spots.length;
    let allowed = failures;
    while (canClaim(allowed + 1, total, target, conf)) allowed++; // rounding up to fill every spot evenly can buy an extra allowed failure
    const trials = [];
    for (const b of brains) for (const sp of spots) for (let i = 0; i < perSpot; i++) trials.push([b, sp]);
    new PyRandom(seed).shuffle(trials);
    const rows = trials.map(([b, sp], i) => ({ run: String(i + 1), brain: b, spot: sp, success: "", reason: "", notes: "" }));
    return [rows, total, perSpot, allowed];
  }
  function planLines(target, failures, conf, spots, brains, seed, total, perSpot, allowed) {
    const out = [`PLAN: prove at least ${pct(target)} success (${pct(conf)} confidence)`, "",
      `Tries per policy: ${total}  (${perSpot} at each of ${spots.length} spots: ${spots.join(", ")})`];
    if (brains.length > 1) out.push(`Policies: ${brains.join(", ")}  (${total * brains.length} tries in all, mixed together)`);
    out.push(`Pass rule: at most ${allowed} failure(s) in ${total} tries means you can claim at least ${pct(target)}.`,
      passChanceLine(total, allowed, target),
      `Order is shuffled so easy and hard spots don't bunch up (seed ${seed}, same seed gives the same order).`);
    return out;
  }
  function csvWrite(rows, fields) { // as Python's csv.DictWriter writes it
    const q = v => (/[",\r\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v);
    return [fields.map(q).join(",")].concat(rows.map(r => fields.map(f => q(String(r[f]))).join(","))).join("\r\n") + "\r\n";
  }
  const planCsv = rows => csvWrite(rows, PLAN_FIELDS);
  function readPlan(text, name) {
    const { fieldnames, rows: raw } = dictRows(text);
    const missing = PLAN_FIELDS.filter(c => !(fieldnames || []).includes(c));
    if (missing.length) throw new Error(`${name} is not a test checklist (no column called ${missing[0]}).`);
    const rows = raw.map(row => { const o = {}; for (const c of PLAN_FIELDS) { const v = row.get(c); o[c] = pyStrip(typeof v === "string" ? v : ""); } return o; });
    if (!rows.length) throw new Error(`${name} has no tries in it`);
    rows.forEach((row, i) => { if (!["", "0", "1"].includes(row.success)) throw new Error(`${name} line ${i + 2}: success must be 1, 0 or empty, not '${row.success}'`); });
    return rows;
  }
  // log(gamma(x)), the way Python's math.lgamma works it out (Lanczos, g = 6.0246...)
  const LANCZOS_NUM = [23531376880.410759688572007674451636754734846804940, 42919803642.649098768957899047001988850926355848959,
    35711959237.355668049440185451547166705960488635843, 17921034426.037209699919755754458931112671403265390,
    6039542586.3520280050642916443072979210699388420708, 1439720407.3117216736632230727949123939715485786772,
    248874557.86205415651146038641322942321632125127801, 31426415.585400194380614231628318205362874684987640,
    2876370.6289353724412254090516208496135991145378768, 186056.26539522349504029498971604569928220784236328,
    8071.6720023658162106380029022722506138218516325024, 210.82427775157934587250973392071336271166969580291,
    2.5066282746310002701649081771338373386264310793408];
  const LANCZOS_DEN = [0, 39916800, 120543840, 150917976, 105258076, 45995730, 13339535, 2637558, 357423, 32670, 1925, 66, 1];
  const LANCZOS_G = 6.024680040776729583740234375;
  function lgamma(x) {
    if (x === Math.floor(x) && x <= 2) return 0;
    let n = 0, d = 0;
    if (x < 5) for (let i = 12; i >= 0; i--) { n = n * x + LANCZOS_NUM[i]; d = d * x + LANCZOS_DEN[i]; }
    else for (let i = 0; i < 13; i++) { n = n / x + LANCZOS_NUM[i]; d = d / x + LANCZOS_DEN[i]; }
    let r = Math.log(n / d) - LANCZOS_G;
    r += (x - 0.5) * (Math.log(x + LANCZOS_G - 0.5) - 1);
    return r;
  }
  function lowerTail(k, n, q) { // the chance of k or fewer events in n tries, exact enough even when it is tiny
    const step = Math.log(q) - Math.log(1 - q);
    let logTerm = n * Math.log(1 - q);
    const logs = [logTerm];
    for (let i = 0; i < k; i++) { logTerm += Math.log((n - i) / (i + 1)) + step; logs.push(logTerm); }
    const top = Math.max(...logs);
    return Math.min(1, Math.exp(top) * fsum(logs.map(v => Math.exp(v - top))));
  }
  function settledAnyTime(successes, failures, target, conf = 0.95) { // a verdict that is safe to check after EVERY try
    const n = successes + failures;
    if (n === 0) return null;
    const bar = Math.log(1 / (1 - conf));
    const logAtTarget = successes * Math.log(target) + failures * Math.log(1 - target);
    const logArea = lgamma(successes + 1) + lgamma(failures + 1) - lgamma(n + 2);
    // `above` is the share of that area lying above the target. Its log is used below, so when the results sit under the
    // target and the share is tiny, it has to be worked out as a tiny number.
    const above = n + 1 > 1000 && successes < (n + 1) * target ? lowerTail(successes, n + 1, target) : binomCdf(successes, n + 1, target), below = 1 - above;
    if (above > 0 && logArea + Math.log(above) - Math.log(1 - target) - logAtTarget >= bar) return "YES";
    if (below > 0 && logArea + Math.log(below) - Math.log(target) - logAtTarget >= bar) return "NO";
    return null;
  }
  const earlyStopConfidence = conf => 1 - (1 - conf) / 5;
  const brainsOf = rows => [...new Set(rows.map(r => r.brain))].sort();
  function testStatus(rows, target, conf, final = false) { // one line per policy, and whether the any-time rule has settled it
    const lines = [], verdicts = new Map(), brains = brainsOf(rows);
    for (const brain of brains) {
      const done = rows.filter(r => r.brain === brain && r.success !== ""), s = done.filter(r => r.success === "1").length, n = done.length;
      if (n === 0) { verdicts.set(brain, null); continue; }
      const v = n >= MIN_TRIES_TO_SETTLE ? settledAnyTime(s, n - s, target, earlyStopConfidence(conf)) : null;
      verdicts.set(brain, v);
      const state = v === "YES" ? `settled: YES, it clears ${pct(target)}` : v === "NO" ? `settled: NO, it is below ${pct(target)}` : "not settled yet";
      const label = brains.length > 1 ? brain + ": " : "";
      lines.push(final ? `   ${label}${s} of ${n} = ${pct(s / n)}` : `   ${label}${s} of ${n} so far = ${pct(s / n)}   (${state})`);
    }
    return [lines, verdicts];
  }
  function planIsLost(rows, brain, target, conf) {
    const mine = rows.filter(r => r.brain === brain);
    return !canClaim(mine.filter(r => r.success === "0").length, mine.length, target, conf);
  }
  function reasonFromAnswer(answer) { // "1;3" or "dropped; my own words" -> the reason cell
    if (!answer) return "";
    const names = splitReasons(answer.replace(/,/g, " ")).map(part => (/^\d+$/.test(part) && Number(part) >= 1 && Number(part) <= REASONS.length ? REASONS[Number(part) - 1] : part));
    return splitReasons(names.join("; ")).join("; ");
  }
  function testNext(rows, target, conf, keepGoing) { // what happens next: ask about a try, stop early, or finish
    const todo = [];
    rows.forEach((r, i) => { if (r.success === "") todo.push(i); });
    const verdicts = testStatus(rows, target, conf)[1];
    if (!keepGoing && todo.length && [...verdicts.values()].every(v => v !== null)) return { kind: "early" };
    if (!todo.length) return { kind: "done" };
    const i = todo[0], several = brainsOf(rows).length > 1;
    return { kind: "ask", index: i, number: rows.length - todo.length + 1, total: rows.length, spot: rows[i].spot, brain: rows[i].brain, several };
  }
  function testUndo(rows) { // reopen the last try that was filled in; returns its row, or null when there is nothing to undo
    let last = -1;
    rows.forEach((r, j) => { if (r.success !== "") last = j; });
    if (last < 0) return null;
    rows[last].success = ""; rows[last].reason = "";
    return rows[last];
  }
  function testHeadsUp(rows, brain, target, conf) {
    const mine = rows.filter(r => r.brain === brain), fails = mine.filter(r => r.success === "0").length, several = brainsOf(rows).length > 1;
    return [`   Heads up: this plan can no longer end in YES${several ? " for " + brain : ""}. ${fails} failure(s) in ${mine.length} tries is too many to back up ${pct(target)},`,
      "   even if every try left works. Keep going to see where it fails, or stop (q) and fix the robot first."];
  }
  function testSummary(rows, target, conf, stoppedEarly) { // the closing words, in pieces
    const done = rows.filter(r => r.success !== ""), left = rows.length - done.length, several = brainsOf(rows).length > 1;
    const [lines, verdicts] = testStatus(rows, target, conf, !left);
    const claims = [];
    if (!left) for (const brain of [...verdicts.keys()].sort()) {
      const mine = rows.filter(r => r.brain === brain);
      claims.push(`   ${several ? brain + ": " : ""}${claimVerdict(mine.filter(r => r.success === "1").length, mine.length, target, conf)}`);
    }
    return { done: done.length, left, lines, claims, several, firstBrain: [...verdicts.keys()].sort()[0],
      notNeeded: stoppedEarly && left ? `   (${left} planned tries were not needed. Add --keep-going if you want to run them anyway.)` : null };
  }
  // The whole of `howsure.py test` with scripted answers, printing what the terminal prints. The page uses the
  // same pieces (testNext, reasonFromAnswer, testUndo, testStatus, testHeadsUp, testSummary) one click at a time.
  function simulateTest(o, answers) {
    const out = [], { target, conf, path } = o;
    let ai = 0;
    const ask = prompt => { out.push("ASK " + prompt); return ai < answers.length ? pyStrip(answers[ai++]) : null; };
    if (!(target > 0 && target < 1)) throw new Error("--target must be between 0 and 1, e.g. 0.9");
    let rows;
    if (o.existing != null) {
      rows = readPlan(o.existing, path);
      out.push(`Picking up ${path}: ${rows.filter(r => r.success !== "").length} of ${rows.length} tries already done.`);
    } else {
      const spots = resolveSpots(o.spots), brains = parseList(o.brains);
      const made = makePlan(target, o.failures, conf, spots, brains.length ? brains : ["robot"], o.seed);
      rows = made[0];
      out.push(`New test: ${rows.length} tries to prove at least ${pct(target)} success (${pct(conf)} confidence).`,
        `Pass rule: at most ${made[3]} failure(s) in ${made[1]} tries${brains.length > 1 ? " per policy" : ""}.`, passChanceLine(made[1], made[3], target),
        `Saved as ${path}. You can quit any time and carry on later with the same command.`);
    }
    out.push("For each try: y = it worked, n = it failed, u = undo the last one, q = quit.", "");
    const warned = new Set(brainsOf(rows).filter(b => planIsLost(rows, b, target, conf)));
    let stoppedEarly = false;
    for (;;) {
      const next = testNext(rows, target, conf, o.keepGoing);
      if (next.kind === "early") { stoppedEarly = true; break; }
      if (next.kind === "done") break;
      const row = rows[next.index];
      let answer = ask(`Try ${next.number} of ${next.total}: put the object on ${next.spot}${next.several ? " with " + next.brain : ""}. Did it work? [y/n/u/q] `);
      if (answer === null || ["q", "quit"].includes(answer.toLowerCase())) break;
      answer = answer.toLowerCase();
      if (answer === "u" || answer === "undo") {
        const undone = testUndo(rows);
        out.push(undone ? `   Undone: the try on ${undone.spot} is open again.` : "   Nothing to undo yet.");
        continue;
      }
      if (YES.has(answer)) { row.success = "1"; row.reason = ""; }
      else if (NO.has(answer)) {
        out.push("   What went wrong? More than one thing: put ; between them, first one first (like 1;3).", "   " + REASONS.map((r, i) => `${i + 1} ${r}`).join("   "));
        row.success = "0"; row.reason = reasonFromAnswer(ask("   Number, or type your own (Enter to skip): "));
      } else { out.push("   Type y if it worked or n if it failed."); continue; }
      out.push(...testStatus(rows, target, conf)[0]);
      if (!warned.has(row.brain) && planIsLost(rows, row.brain, target, conf)) { warned.add(row.brain); out.push(...testHeadsUp(rows, row.brain, target, conf)); }
    }
    const sum = testSummary(rows, target, conf, stoppedEarly);
    out.push("");
    if (!sum.done) { out.push(`Nothing recorded yet. Run the same command again when you are ready: it is saved in ${path}.`); return { lines: out, csv: planCsv(rows) }; }
    if (stoppedEarly) out.push("You can stop here. The answer is settled, and this rule is safe to check after every try:");
    else if (sum.left) out.push(`Stopped with ${sum.left} tries to go. Everything so far is saved in ${path}:`);
    else out.push("All tries done:");
    out.push(...sum.lines);
    if (sum.notNeeded) out.push(sum.notNeeded);
    if (!sum.left) out.push("", `Can you claim at least ${pct(target)} success? (${pct(conf)} confidence)`, ...sum.claims);
    out.push("", `For the full verdict and the one-page report: python howsure.py ship ${path} --target ${pyG(target)}${sum.several ? " --brain " + sum.firstBrain : ""}`);
    return { lines: out, csv: planCsv(rows) };
  }

  function shipFrom(rows, columns, blanks, fileName, target, conf, brainAsked, rareItems) {
    if (!(target > 0 && target < 1)) throw new Error("The target must be between 0% and 100%, e.g. 90");
    const brains = [...new Set(rows.map(r => r.brain))].sort();
    let brain;
    if (brainAsked) {
      if (!brains.includes(brainAsked)) throw new Error(`No policy called '${brainAsked}' in ${fileName}. It has: ${brains.join(", ")}`);
      brain = brainAsked;
    } else if (brains.length === 1) brain = brains[0];
    else { const err = new Error(`${fileName} has ${brains.length} policies. A ship report is about one: pick it below.`); err.brains = brains; throw err; }
    rows = rows.filter(r => r.brain === brain);
    const asked = parseRare(rareItems || []);
    let rare;
    if (asked.length) {
      for (const [name] of asked) if (!columns.has(name) && !columns.has("reason"))
        throw new Error(`${name}: this file has no ${name} column and no failure reasons to count it from`);
      rare = asked;
    } else rare = [...columns].some(c => c !== "(tasks)") ? [["collision", null]] : [];
    const unfinished = blanks.filter(b => b[1] === brain).length;
    return { facts: shipFacts(rows, columns, brain, target, conf, rare, unfinished), blanks: blanks.length, brains };
  }
  // ---------- tasks: a test made of many different tasks (the same words as cmd_tasks in howsure.py) ----------
  const TASK_COLS = ["task", "task_name", "task name"], POLICY_COLS = ["policy", "model", "method", "checkpoint", "name"];
  const GROUP_COLS = ["group", "robot", "suite", "embodiment"], SUCC_COLS = ["successes", "success", "passed", "succeeded", "wins"];
  const TRIES_COLS = ["tries", "trials", "rollouts", "episodes", "n"];
  function betaInc(a, b, x) { // the regularized incomplete beta function, by continued fraction
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    const front = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log(1 - x));
    if (x > (a + 1) / (a + b + 2)) return 1 - betaInc(b, a, 1 - x);
    const tiny = 1e-300;
    let c = 1, d = 1 - (a + b) * x / (a + 1);
    d = 1 / (Math.abs(d) > tiny ? d : tiny);
    let total = d;
    for (let m = 1; m < 500; m++) {
      for (const top of [m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)), -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))]) {
        d = 1 + top * d;
        d = 1 / (Math.abs(d) > tiny ? d : tiny);
        c = 1 + top / c;
        c = Math.abs(c) > tiny ? c : tiny;
        total *= d * c;
      }
      if (Math.abs(d * c - 1) < 1e-14) break;
    }
    return front * total / a;
  }
  function tCutoff(freedom, conf = 0.95) { // Student's t: how many standard errors wide a range from a few numbers must be
    let low = 0, high = 1e6;
    for (let i = 0; i < 200; i++) {
      const mid = (low + high) / 2;
      if (betaInc(freedom / 2, 0.5, freedom / (freedom + mid * mid)) > 1 - conf) low = mid; else high = mid;
    }
    return (low + high) / 2;
  }
  function tasksRange(rates, conf = 0.95) { // [average, low, high] for tasks LIKE these: each task counts once
    const n = rates.length;
    if (n < 2) throw new Error("need at least 2 tasks to say anything about tasks like these");
    const average = pySum(rates) / n;
    const spread = Math.sqrt(pySum(rates.map(r => (r - average) * (r - average))) / (n - 1));
    const half = tCutoff(n - 1, conf) * spread / Math.sqrt(n);
    return [average, Math.max(0, average - half), Math.min(1, average + half)];
  }
  const big = v => (typeof v === "bigint" ? v : BigInt(v));
  const bigAbs = v => (v < 0n ? -v : v);
  function signflipP(diffs) { // exact sign-flip test across tasks: every way the per-task wins could have fallen is counted
    const moved = diffs.map(big).filter(d => d !== 0n);
    if (!moved.length) return 1;
    const observed = bigAbs(moved.reduce((a, d) => a + d, 0n));
    let ways = new Map([[0n, 1n]]);
    for (const d of moved) {
      const step = new Map(), size = bigAbs(d);
      for (const [total, count] of ways) for (const next of [total + size, total - size]) step.set(next, (step.get(next) || 0n) + count);
      ways = step;
    }
    let hits = 0n;
    for (const [total, count] of ways) if (bigAbs(total) >= observed) hits += count;
    return bigDiv(hits, 2n ** BigInt(moved.length));
  }
  function pyInt(cell) { // int() on a table cell, or null when Python would refuse it
    if (typeof cell !== "string") return null;
    const text = pyStrip(cell);
    return /^[+-]?\d+(_\d+)*$/.test(text) ? Number(text.replace(/_/g, "")) : null;
  }
  const pyRepr = s => (s.includes("'") && !s.includes('"') ? `"${s.replace(/\\/g, "\\\\")}"` : `'${s.replace(/\\/g, "\\\\").replace(/'/g, "\\'")}'`);
  function readTasks(text, name) { // one row per task and policy: task, policy, successes, tries, and optionally a group such as the robot
    const { fieldnames, rows } = dictRows(text), header = fieldnames || [];
    const cols = {};
    for (const [key, options] of [["task", TASK_COLS], ["policy", POLICY_COLS], ["successes", SUCC_COLS], ["tries", TRIES_COLS], ["group", GROUP_COLS]]) cols[key] = pickColumn(header, options);
    const missing = ["task", "policy", "successes", "tries"].filter(k => !cols[k]);
    if (missing.length) throw new Error(`${name}: no column for ${missing.join(", ")}. Needed: task, policy, successes, tries (and optionally group or robot).`);
    const data = new Map(), groups = new Map(), order = [];
    rows.forEach((row, i) => {
      const line = i + 2, task = pyStrip(row.get(cols.task) || ""), policy = pyStrip(row.get(cols.policy) || "");
      if (!task && !policy) return;
      const succ = pyInt(row.get(cols.successes)), tries = pyInt(row.get(cols.tries));
      if (succ === null || tries === null) throw new Error(`${name} line ${line}: successes and tries must be whole numbers`);
      if (tries <= 0 || !(0 <= succ && succ <= tries)) throw new Error(`${name} line ${line}: need 0 <= successes <= tries and tries > 0 (got ${succ} of ${tries})`);
      if (data.has(policy) && data.get(policy).has(task)) throw new Error(`${name} line ${line}: ${policy} already has a row for task ${pyRepr(task)}`);
      if (!data.has(policy)) data.set(policy, new Map());
      data.get(policy).set(task, [succ, tries]);
      if (!order.includes(task)) order.push(task);
      if (cols.group) groups.set(task, pyStrip(row.get(cols.group) || ""));
    });
    if (!data.size) throw new Error(`${name}: no rows`);
    return { data, order, groups };
  }
  function tasksFacts(text, name, conf = 0.95, allPairs = false) { // everything cmd_tasks works out, as numbers
    const { data, order, groups } = readTasks(text, name), alpha = 1 - conf;
    const shared = order.filter(t => [...data.values()].every(rows => rows.has(t)));
    if (shared.length < 2) throw new Error("need at least 2 tasks that every policy ran");
    const cell = (p, t) => data.get(p).get(t), rate = (p, t) => cell(p, t)[0] / cell(p, t)[1];
    const count = (p, tasks, i) => tasks.reduce((a, t) => a + cell(p, t)[i], 0);
    const key = new Map([...data.keys()].map(p => [p, -pySum(shared.map(t => rate(p, t)))]));
    const ranked = [...data.keys()].sort((a, b) => key.get(a) - key.get(b));
    const once = ranked.every(p => shared.every(t => cell(p, t)[1] === 1));
    const policies = ranked.map(p => {
      const succ = count(p, shared, 0), tries = count(p, shared, 1), [lo, hi] = successRange(succ, tries, conf);
      const [, tLo, tHi] = tasksRange(shared.map(t => rate(p, t)), conf);
      return { name: p, succ, tries, lo, hi, tLo, tHi };
    });
    const named = new Map(policies.map(f => [f.name, f]));
    const pairNames = [];
    if (allPairs) ranked.forEach((a, i) => ranked.slice(i + 1).forEach(b => pairNames.push([a, b])));
    else ranked.slice(0, -1).forEach((a, i) => pairNames.push([a, ranked[i + 1]]));
    const gcd = (a, b) => { while (b) [a, b] = [b, a % b]; return a; };
    const pairs = pairNames.map(([a, b]) => {
      let diffs;
      if (shared.every(t => cell(a, t)[1] === cell(b, t)[1])) diffs = shared.map(t => BigInt(cell(a, t)[0] - cell(b, t)[0]));
      else { // put each task on a common scale so the differences stay whole numbers
        const dens = shared.map(t => BigInt(cell(a, t)[1]) * BigInt(cell(b, t)[1]));
        const scale = dens.reduce((l, d) => l / gcd(l, d) * d, 1n);
        diffs = shared.map((t, i) => (BigInt(cell(a, t)[0]) * BigInt(cell(b, t)[1]) - BigInt(cell(b, t)[0]) * BigInt(cell(a, t)[1])) * (scale / dens[i]));
      }
      const p = signflipP(diffs), wins = diffs.filter(d => d > 0n).length, losses = diffs.filter(d => d < 0n).length;
      const gap = pySum(shared.map(t => rate(a, t) - rate(b, t))) / shared.length;
      const pooled = fisherTwoSided(named.get(a).succ, named.get(a).tries, named.get(b).succ, named.get(b).tries);
      return { a, b, gap, p, wins, losses, ties: diffs.length - wins - losses, clear: p < alpha, pooled, flips: (pooled < alpha) !== (p < alpha) };
    });
    let byGroup = null;
    if (groups.size && new Set(groups.values()).size > 1) {
      const names = [];
      for (const t of shared) { const g = groups.has(t) ? groups.get(t) : ""; if (!names.includes(g)) names.push(g); }
      byGroup = names.map(g => {
        const mine = shared.filter(t => (groups.has(t) ? groups.get(t) : "") === g);
        return { name: g, tasks: mine.length, cells: ranked.map(p => [count(p, mine, 0), count(p, mine, 1)]) };
      });
    }
    return { name, conf, alpha, allPairs, tasks: shared.length, leftOut: order.length - shared.length, once, ranked, policies, pairs, byGroup };
  }
  function cmdTasks(text, name, conf = 0.95, allPairs = false) { // the lines howsure.py tasks prints
    const f = tasksFacts(text, name, conf, allPairs), out = [];
    const width = Math.max(...f.ranked.map(p => [...p].length));
    out.push(`TASKS: ${name}  (${f.tasks} tasks, ${f.ranked.length} ${f.ranked.length === 1 ? "policy" : "policies"}, ${pct(conf)} confidence)`);
    if (f.leftOut) out.push(`Note: ${f.leftOut} ${f.leftOut === 1 ? "task was" : "tasks were"} left out because not every policy ran ${f.leftOut === 1 ? "it" : "them"}.`);
    out.push("", "1. Each policy");
    for (const p of f.policies) {
      out.push(`   ${padEnd(p.name, width)}  ${p.succ} of ${p.tries} = ${pct(p.succ / p.tries)}`);
      if (f.once) out.push(`   ${padEnd("", width)}  probably ${pct(p.lo)} to ${pct(p.hi)}`);
      else out.push(`   ${padEnd("", width)}  on these exact tasks: ${pct(p.lo)} to ${pct(p.hi)}     on tasks like these: ${pct(p.tLo)} to ${pct(p.tHi)}`);
    }
    if (f.once) out.push(`   Every task was tried once, so the ${f.tasks} tries are separate and one range covers both questions.`);
    else out.push("   'These exact tasks' pools every episode. 'Tasks like these' counts each task once, because episodes",
      "   on one task are not separate evidence about other tasks. For a claim about new tasks, use the second.");
    if (f.ranked.length > 1) {
      out.push("", `2. Which gaps are clear (${allPairs ? "every pair" : "neighbours in the ranking"}, same tasks, task by task)`);
      for (const g of f.pairs) {
        out.push(`   ${g.a} vs ${g.b}: ${pct(Math.abs(g.gap)).slice(0, -1)} points apart   ${g.clear ? "CLEAR" : "CAN'T TELL"}`);
        out.push(`      task by task: ${g.a} ahead on ${g.wins}, behind on ${g.losses}, level on ${g.ties}`);
        out.push(`      ${gapLine(g.p, f.alpha, "they were equally good on tasks like these")}`);
        if (!f.once) out.push(`      Pooling every episode instead gives ${howOften(g.pooled, f.alpha)}. That only speaks for these exact tasks.${g.flips ? " It gives the other verdict here." : ""}`);
      }
      const clear = f.pairs.filter(g => g.clear).length;
      out.push(`   ${clear} of ${f.pairs.length} ${f.pairs.length === 1 ? "gap" : "gaps"} ${clear === 1 || f.pairs.length === 1 ? "is" : "are"} clear.`);
    }
    if (f.byGroup) {
      out.push("", `${f.ranked.length > 1 ? 3 : 2}. By group (successes of tries)`);
      const gwidth = Math.max(...f.byGroup.map(g => [...g.name].length), 5);
      const cells = f.byGroup.map(g => g.cells.map(([s, n]) => `${s} of ${n}`));
      const widths = f.ranked.map((p, i) => Math.max([...p].length, ...cells.map(row => row[i].length)));
      out.push(`   ${padEnd("group", gwidth)}  tasks  ` + f.ranked.map((p, i) => padStart(p, widths[i])).join("  "));
      f.byGroup.forEach((g, r) => out.push(`   ${padEnd(g.name, gwidth)}  ${padStart(String(g.tasks), 5)}  ` + cells[r].map((c, i) => padStart(c, widths[i])).join("  ")));
    }
    return { lines: out, facts: f };
  }

  // the whole ship flow, as cmd_ship does it (minus the terminal printing)
  function ship(text, fileName, target, conf, brainAsked, rareItems) {
    if (!(target > 0 && target < 1)) throw new Error("The target must be between 0% and 100%, e.g. 90");
    const blanks = [], [rows, columns] = readRows(text, fileName, blanks);
    return shipFrom(rows, columns, blanks, fileName, target, conf, brainAsked, rareItems);
  }
  function shipLerobot(infoText, fileName, runName, target, conf, rareItems) {
    if (!(target > 0 && target < 1)) throw new Error("The target must be between 0% and 100%, e.g. 90");
    const [rows, columns] = lerobotRows(readLerobot(infoText, fileName)[0], runName);
    return shipFrom(rows, columns, [], fileName, target, conf, null, rareItems);
  }

  return { VERSION, pct, pctFloor, pctCeil, pyG, fixed, successRange, binomCdf, triesNeeded, fisherTwoSided, matchedLuck,
    atLeast, atMost, judge, claimVerdict, planWords, about, easierPlan, passChanceLine, gapRange, matchedGapRange, points, gapSizeLine, separator, fisherCutoffs, binomialWeights, chanceToTell, triesToCompare, cmdComparePlan, luck, howOften, gapLine, cmdRange, cmdNeed, cmdCompare, cmdMatched,
    chanceToPass, csvRecords, dictRows, readRows, splitReasons, countReasons, inRunOrder, driftCheck, driftLine, countRare, parseRare,
    shipFacts, shipPage, shipCommand, ship, shipLerobot, shQuote, esc, DISCLAIMER,
    PyRandom, readScores, averageRange, differenceRange, permutationP, num, cmdScores, smallestP, triesEachToSettle, roundEstimate, fixedUp, readLerobot, matchBySeed, cmdLerobot, lerobotRows,
    REASONS, PLAN_FIELDS, SPOT_GROUPS, parseList, resolveSpots, makePlan, planLines, planCsv, readPlan, lgamma, lowerTail, settledAnyTime,
    earlyStopConfidence, testStatus, planIsLost, reasonFromAnswer, testNext, testUndo, testHeadsUp, testSummary, simulateTest,
    betaInc, tCutoff, tasksRange, signflipP, readTasks, tasksFacts, cmdTasks };
})();
if (typeof module !== "undefined") module.exports = HS;
