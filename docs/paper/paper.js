// howsure paper check: find success counts in pasted text and put ranges on them.
// The parser is plain functions so it can be tested in Node.
(function (root) {
  "use strict";

  const COUNT = /(^|[^\d\/.])(\d{1,6})\s*(\/|out of|of)\s*(\d{1,6})(?![\d\/])/gi;
  const PERCENT = /(^|[^\d.])(\d{1,3}(?:\.\d+)?)\s*%/g;
  const PLAIN = /(^|[^\d.\/%])(\d{1,3}\.\d+|\d{1,3})(?![\d.%\/])/g;

  function cleanLabel(text) {
    return text.replace(/[|:;=,(\[{\uFF0C\uFF1A\uFF1B\u3001]+\s*$/, "").replace(/^[\s|:;,\uFF0C\uFF1A\uFF1B\u3001)\]}\-–—•*]+/, "").replace(/\s+/g, " ").trim().slice(-60).trim();
  }

  // how close a printed percentage must be to s/n: half a unit in its last printed place
  function fitsPercent(p, text, n) {
    const decimals = (text.split(".")[1] || "").length;
    const s = Math.round(p * n / 100);
    const tol = 0.5 * Math.pow(10, -decimals) + 1e-9;
    return Math.abs(100 * s / n - p) <= tol ? s : null;
  }

  const IN_TRIES = /(^|[^\d.])(\d{1,6})\s+(?:successes|successful (?:trials|tries|runs|episodes|rollouts)|succeeded)\s+(?:in|out of|of)\s+(\d{1,6})\s+(?:trials|tries|runs|episodes|rollouts|attempts)/gi;

  // does a printed percentage agree with a count, to its last printed digit?
  function samePercent(text, h) {
    const decimals = (text.split(".")[1] || "").length;
    return Math.abs(100 * h.s / h.n - +text) <= 0.5 * Math.pow(10, -decimals) + 1e-9;
  }

  // Words that can sit between a count and its own percentage without naming a new result: "19/20 trials, or about 95%".
  const FILLER = /\b(?:success(?:es)?|successful|succeeded|passed|rate|rates|or|i\.?e|about|approx(?:imately)?|roughly|around|which|is|was|are|that|trials?|tries|runs?|episodes?|rollouts?|attempts?|total|overall|mean|average|giving|gives|gave|means|meaning|equals?|looks|like|so|far|only|just|measured|to|confidence|intervals?|range|wilson|ci|cis)\b/gi;
  // Is there a name between the two numbers? If there is, they are two results. If not, they are one result printed twice.
  function namesSomething(gap) {
    return /\p{L}/u.test(gap.replace(/\([^()]*\)|\[[^\[\]]*\]/g, " ").replace(FILLER, " ").replace(/\ba\b/g, " "));
  }

  // "own": this percentage belongs to a count next to it. "unclear": right beside a count, no name, and it doesn't agree. null: its own result.
  function besideCount(line, hits, start, end, text) {
    const before = hits.filter(h => h.end <= start).sort((a, b) => b.end - a.end)[0];
    if (hits.some(h => start >= h.start && start < h.end)) return "own";
    if (before) {
      const gap = line.slice(before.end, start);
      if (/^[^()\[\]]{0,14}[(\[][^()\[\]]*$/.test(gap) && !namesSomething(gap.replace(/[(\[]/g, " "))) return "own"; // 19/20 (95%) or 19/20 [76%, 99%]
      if (gap.length < 60 && !namesSomething(gap)) {
        if (samePercent(text, before) || /\u00B1|\+\/-|\b(?:ci|confidence|interval|range)\b/i.test(gap)) return "own";
        if (gap.length < 14) return "unclear";
      }
    }
    const after = hits.filter(h => h.start >= end).sort((a, b) => a.start - b.start)[0];
    if (after) {
      const gap = line.slice(end, after.start);
      if (gap.length < 30 && !namesSomething(gap) && samePercent(text, after)) { after.start = start; return "own"; } // 95% (19/20): the name comes before the percentage
      if (/^\s*[(\[]\s*$/.test(gap)) return "unclear"; // 85% (19/20)
    }
    return null;
  }

  // the words just before a number: the last phrase, without joining words
  function localLabel(text) {
    const pieces = text.replace(/[:\uFF1A]\s*$/, "").split(/:\s|;\s|,\s|\.\s|\(|\)/);
    let label = cleanLabel(pieces[pieces.length - 1] || "");
    label = label.replace(/^(?:vs\.?|versus|against|and|while|but|with|compared (?:to|with))\s+/i, "")
                 .replace(/\s+(?:reached|reaches|got|gets|achieved|achieves|scored|scores|succeeded|at|with|of|is|was|=)$/i, "").trim();
    return /^[\d\s.%\/]*$/.test(label) ? "" : label;
  }

  function cellsOf(line) {
    if (!/\t|\|/.test(line)) return null;
    const cells = line.split(/\t|\|/).map(c => c.trim());
    while (cells.length && cells[0] === "") cells.shift();
    while (cells.length && cells[cells.length - 1] === "") cells.pop();
    return cells.length >= 2 ? cells : null;
  }

  function hitsIn(line, tries, plain, warnings, li) {
    const hits = [];
    let m;
    IN_TRIES.lastIndex = 0;
    while ((m = IN_TRIES.exec(line))) {
      const start = m.index + m[1].length, s = +m[2], n = +m[3];
      if (n >= 1 && s <= n) hits.push({ start, end: m.index + m[0].length, s, n, words: true });
    }
    COUNT.lastIndex = 0;
    while ((m = COUNT.exec(line))) {
      const start = m.index + m[1].length, s = +m[2], n = +m[4];
      const word = m[3].toLowerCase();
      if (n < 1 || s > n) continue;
      if (word === "/" && n >= 1900 && n <= 2100 && s <= 31) continue; // a date like 12/2026
      if (hits.some(h => h.words && h.s === s && h.n === n && start >= h.end && start - h.end < 40)) continue; // "49 successes in 120 trials, 49/120": one result
      hits.push({ start, end: m.index + m[0].length, s, n });
    }
    const near = (i) => hits.some(h => i >= h.start && i < h.end + 14);
    const pctHits = [];
    PERCENT.lastIndex = 0;
    while ((m = PERCENT.exec(line))) {
      const start = m.index + m[1].length;
      const end = m.index + m[0].length, beside = besideCount(line, hits, start, end, m[2]);
      if (beside === "own") continue;
      if (beside === "unclear") { warnings.push({ kind: "unclear", line: li + 1, text: m[2] + "%" }); continue; }
      pctHits.push({ start, end, text: m[2] });
    }
    if (plain) {
      PLAIN.lastIndex = 0;
      while ((m = PLAIN.exec(line))) {
        const start = m.index + m[1].length, v = +m[2];
        if (v > 100 || pctHits.some(h => start >= h.start && start < h.end)) continue;
        // a bare number followed by a word ("over 5 seeds") only counts when it is well away from a count
        const wordNext = /^\s*[a-z]/.test(line.slice(m.index + m[0].length));
        if (wordNext ? near(start) : besideCount(line, hits, start, m.index + m[0].length, m[2])) continue;
        if (/[A-Za-z]$/.test(line.slice(0, start)) || /^[A-Za-z]/.test(line.slice(m.index + m[0].length))) continue; // part of a name like pi0 or GR00T
        pctHits.push({ start, end: m.index + m[0].length, text: m[2], plain: true });
      }
    }
    for (const h of pctHits) {
      const p = +h.text;
      if (!(p >= 0 && p <= 100)) continue;
      const shown = h.text + (h.plain ? "" : "%");
      if (!tries) { warnings.push({ kind: "notries", line: li + 1, text: shown }); continue; }
      const s = fitsPercent(p, h.text, tries);
      if (s === null) { warnings.push({ kind: "nofit", line: li + 1, text: shown, tries }); continue; }
      hits.push({ start: h.start, end: h.end, s, n: tries, fromPercent: shown });
    }
    return hits.sort((a, b) => a.start - b.start);
  }

  function parse(text, opts) {
    opts = opts || {};
    const tries = opts.tries > 0 ? Math.floor(opts.tries) : 0;
    const found = [], warnings = [];
    let lastHeading = "", header = null;
    const lines = String(text || "").split(/\r?\n/);
    lines.forEach((line, li) => {
      if (/^\s*\|?\s*:?-{2,}/.test(line)) return; // a markdown table rule
      const cells = cellsOf(line);
      if (cells) {
        const cellHits = cells.map(c => hitsIn(c, tries, opts.plain, warnings, li));
        if (cellHits.every(h => h.length === 0)) { header = cells; return; }
        // "19/20 | 95%": a rate column repeating the count beside it is the same result, unless its heading names something else
        const named = header && header.length === cells.length;
        const repeats = cellHits.map((hs, ci) => hs.length === 1 && hs[0].fromPercent && !localLabel(cells[ci].slice(0, hs[0].start)) &&
          (!named || !header[ci] || /%|rate|success|percent|measured|\bSR\b/i.test(header[ci])) &&
          [cellHits[ci - 1], cellHits[ci + 1]].some(o => o && o.length === 1 && !o[0].fromPercent && samePercent(hs[0].fromPercent.replace("%", ""), o[0])));
        repeats.forEach((yes, ci) => { if (yes) cellHits[ci] = []; });
        const rowName = cleanLabel(cells[0]);
        cellHits.forEach((hs, ci) => hs.forEach((h, k) => {
          const inCell = localLabel(cells[ci].slice(0, h.start));
          const col = header && header.length === cells.length ? cleanLabel(header[ci]) : "";
          const parts = [ci === 0 ? "" : rowName, col, inCell].filter(Boolean);
          let label = parts.join(", ") || (lastHeading || "Line " + (li + 1));
          if (hs.length > 1 && !inCell) label += " (" + (k + 1) + ")";
          found.push({ label, s: h.s, n: h.n, fromPercent: h.fromPercent || null, line: li + 1 });
        }));
        return;
      }
      header = null;
      const hits = hitsIn(line, tries, opts.plain, warnings, li);
      if (!hits.length) {
        const t = cleanLabel(line.replace(/\s+\d[\d.%\/\s]*$/, ""));
        if (t) lastHeading = t.slice(0, 40);
        return;
      }
      const colon = line.slice(0, hits[0].start).match(/^([^:]{1,40}):\s/);
      const rowName = colon ? cleanLabel(colon[1]) : "";
      let prevEnd = colon ? colon[0].length : 0;
      hits.forEach((h, k) => {
        const local = localLabel(line.slice(prevEnd, h.start));
        const base = rowName || (local ? "" : lastHeading);
        let label = [base, local].filter(Boolean).join(", ") || "Line " + (li + 1);
        if (!local && hits.length > 1) label += " (" + (k + 1) + ")";
        found.push({ label, s: h.s, n: h.n, fromPercent: h.fromPercent || null, line: li + 1 });
        prevEnd = h.end;
      });
    });
    return { results: found, warnings };
  }

  function arxivId(text) {
    const m = String(text || "").match(/(\d{4}\.\d{4,5})(v\d+)?/);
    return m ? m[1] : null;
  }

  // encode results for a share link: label~s~n per result, joined by |
  function encode(results) {
    return results.map(r => [r.label.replace(/[~|]/g, " "), r.s, r.n].join("~")).join("|");
  }
  function decode(hash) {
    try {
      return decodeURIComponent(hash).split("|").map(part => {
        const bits = part.split("~");
        if (bits.length < 3) return null;
        const n = +bits.pop(), s = +bits.pop(), label = bits.join(" ");
        return Number.isInteger(s) && Number.isInteger(n) && n >= 1 && s >= 0 && s <= n ? { label, s, n } : null;
      }).filter(Boolean);
    } catch (e) { return []; }
  }

  const api = { parse, arxivId, encode, decode, fitsPercent };
  if (typeof module !== "undefined") module.exports = api;
  root.HSPaper = api;

  if (typeof document === "undefined") return;

  // ---------- page ----------
  // the engine declares a top-level const HS, which is global but not a window property
  const HS = typeof root.HS !== "undefined" ? root.HS : (0, eval)("HS");
  const $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const one = x => { const t = (100 * x).toFixed(1); return (t.endsWith(".0") ? t.slice(0, -2) : t) + "%"; };
  const rangeText = (lo, hi) => (lo <= 0 ? "0%" : one(lo)) + " to " + (hi >= 1 ? "100%" : one(hi));
  const floorPct = x => x <= 0 ? "0%" : (Math.floor(x * 1000 + 1e-9) / 10).toFixed(1).replace(/\.0$/, "") + "%";
  const chanceText = p => p >= 0.9995 ? "100%" : p < 0.001 ? "under 0.1%" : one(p);
  let current = [];

  function render(results) {
    current = results;
    $("out").hidden = false;
    const tbody = $("rows");
    tbody.innerHTML = "";
    let widthSum = 0, small = 0;
    results.forEach((r, i) => {
      const [lo, hi] = HS.successRange(r.s, r.n);
      widthSum += hi - lo;
      if (r.n <= 20) small++;
      const tr = document.createElement("tr");
      tr.innerHTML = `<td class="l"><input class="lab" data-i="${i}" value="${esc(r.label)}" aria-label="Name of result ${i + 1}"></td>` +
        `<td>${r.s} of ${r.n}${r.fromPercent ? `<br><span class="muted">from ${esc(r.fromPercent)}</span>` : ""}</td>` +
        `<td>${one(r.s / r.n)}</td><td class="hi">${rangeText(lo, hi)}</td><td>${floorPct(HS.atLeast(r.s, r.n))}</td>` +
        `<td><a href="/tool/#check?s=${r.s}&amp;n=${r.n}">Rerun</a></td>`;
      tbody.appendChild(tr);
    });
    tbody.querySelectorAll("input.lab").forEach(inp => inp.addEventListener("input", e => {
      current[+e.target.dataset.i].label = e.target.value; fillSelects();
    }));
    const avg = results.length ? Math.round(100 * widthSum / results.length) : 0;
    $("summary").innerHTML = results.length
      ? `<strong>Found ${results.length} result${results.length === 1 ? "" : "s"}.</strong> ` +
        (small ? `${small} of them come from 20 tries or fewer. ` : "") +
        `On average, the range behind each one is <strong>${avg} points wide</strong>.`
      : "No success counts found. Check that counts look like <code>19/20</code> or <code>19 of 20</code>, or fill in the tries per result for percentages.";
    fillSelects();
    $("cmpOut").innerHTML = "";
  }

  function fillSelects() {
    for (const [id, pick] of [["a", 0], ["b", 1]]) {
      const sel = $(id), keep = sel.value;
      sel.innerHTML = current.map((r, i) => `<option value="${i}">${esc(r.label)} (${r.s} of ${r.n})</option>`).join("");
      sel.value = keep !== "" && +keep < current.length ? keep : String(Math.min(pick, Math.max(0, current.length - 1)));
    }
  }

  function compareLine(a, b) {
    const p = HS.fisherTwoSided(a.s, a.n, b.s, b.n);
    const ra = a.s / a.n, rb = b.s / b.n;
    let verdict, more = "";
    if (p < 0.05) verdict = "That's a real difference.";
    else if (ra === rb) verdict = "They're tied.";
    else {
      verdict = "Can't tell yet.";
      const rA = Math.min(Math.max(ra, 0.005), 0.995), rB = Math.min(Math.max(rb, 0.005), 0.995);
      if (rA !== rB) {
        try { const [t] = HS.triesToCompare(rA, rB); more = ` Telling ${one(ra)} from ${one(rb)} would take about ${t.toLocaleString("en-US")} tries each.`; } catch (e) { /* rates too close */ }
      }
    }
    return { p, verdict, more };
  }

  function compareOne() {
    const a = current[+$("a").value], b = current[+$("b").value];
    if (!a || !b) return;
    if (a === b) { $("cmpOut").innerHTML = `<div class="note">Pick two different results.</div>`; return; }
    const { p, verdict, more } = compareLine(a, b);
    $("cmpOut").innerHTML = `<div class="note verdict"><strong>${verdict}</strong> ${esc(a.label)} got ${a.s} of ${a.n}, ${esc(b.label)} got ${b.s} of ${b.n}. ` +
      `If they were equally good, a gap this size would show up by chance ${chanceText(p)} of the time.${more}</div>`;
  }

  // results that share the part of their name before the first comma (a task, a row) are compared with each other
  const groupOf = r => { const i = r.label.indexOf(", "); return i > 0 ? r.label.slice(0, i) : ""; };

  function compareAll() {
    if (current.length < 2) return;
    const groups = new Map();
    current.forEach((r, i) => { const g = groupOf(r); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(i); });
    const grouped = groups.size > 1 && [...groups.values()].some(g => g.length > 1);
    const pairs = [];
    const add = idx => { for (let x = 0; x < idx.length; x++) for (let y = x + 1; y < idx.length; y++) pairs.push([idx[x], idx[y]]); };
    if (grouped) for (const idx of groups.values()) add(idx); else add(current.map((_, i) => i));
    if (!pairs.length) { $("cmpOut").innerHTML = `<div class="note">Each task has only one result, so there's nothing to compare within a task. Pick two results above to compare them anyway.</div>`; return; }
    if (pairs.length > 200) { $("cmpOut").innerHTML = `<div class="note warn">That's ${pairs.length} pairs, too many to list. Compare them two at a time.</div>`; return; }
    let real = 0, rows = "";
    for (const [i, j] of pairs) {
      const a = current[i], b = current[j], { p, verdict } = compareLine(a, b);
      if (p < 0.05) real++;
      rows += `<tr><td class="l">${esc(a.label)} (${a.s}/${a.n})<br>vs ${esc(b.label)} (${b.s}/${b.n})</td><td>${verdict}</td><td>${chanceText(p)}</td></tr>`;
    }
    const total = pairs.length;
    $("cmpOut").innerHTML = `<div class="note"><strong>${real} of ${total} pairs are clearly different.</strong> The other ${total - real} could be chance.` +
      (grouped ? ` Only results in the same task or row are compared.` : "") + `</div>` +
      `<div class="wrap"><table class="pairs"><thead><tr><th>Pair</th><th>Verdict</th><th>Chance of a gap this size</th></tr></thead><tbody>${rows}</tbody></table></div>` +
      `<p class="hint">Comparing many pairs at once means a few "real" ones can still be luck. Treat a gap near 5% with care.</p>`;
  }

  function run() {
    const { results, warnings } = parse($("src").value, { tries: +$("tries").value, plain: $("plain").checked });
    render(results);
    const nt = warnings.filter(w => w.kind === "notries"), nf = warnings.filter(w => w.kind === "nofit");
    let html = "";
    if (nt.length) html += `<div class="note warn">Skipped ${nt.length} percentage${nt.length === 1 ? "" : "s"} (like ${esc(nt[0].text)} on line ${nt[0].line}) because howsure doesn't know how many tries ${nt.length === 1 ? "it is" : "they are"} out of. Fill in "Tries per result" to include them.</div>`;
    if (nf.length) html += `<div class="note warn">Skipped ${nf.length} number${nf.length === 1 ? "" : "s"} (like ${esc(nf[0].text)} on line ${nf[0].line}) that can't come from ${nf[0].tries} tries. They may be out of a different number of tries, or not success rates at all.</div>`;
    const un = warnings.filter(w => w.kind === "unclear");
    if (un.length) html += `<div class="note warn">Skipped ${un.length} percentage${un.length === 1 ? "" : "s"} (like ${esc(un[0].text)} on line ${un[0].line}) next to a count that ${un.length === 1 ? "it doesn't" : "they don't"} match. If ${un.length === 1 ? "it's a separate result, give it a name or its own line" : "they're separate results, give each a name or its own line"}.</div>`;
    $("warnings").innerHTML = html;
    history.replaceState(null, "", results.length ? "#r=" + encodeURIComponent(encode(results)) : location.pathname);
  }

  // ---------- copy the table for a paper or a README ----------
  const NOTE = "95% ranges are Wilson intervals. \"At least\" is the one-sided 95% Clopper-Pearson bound, rounded down. Computed with howsure (howsure.dev).";
  function tableRows() {
    return current.map(r => {
      const [lo, hi] = HS.successRange(r.s, r.n);
      return [r.label, `${r.s}/${r.n}`, one(r.s / r.n), rangeText(lo, hi), floorPct(HS.atLeast(r.s, r.n))];
    });
  }
  function asMarkdown() {
    const cell = c => String(c).replace(/\|/g, "/");
    return "| Result | Count | Rate | 95% range | At least |\n|---|---|---|---|---|\n" +
      tableRows().map(r => "| " + r.map(cell).join(" | ") + " |").join("\n") + "\n\n" + NOTE + "\n";
  }
  function asLatex() {
    const tex = c => String(c).replace(/\\/g, "\\textbackslash{}").replace(/([%&_#$])/g, "\\$1").replace(/~/g, "\\textasciitilde{}").replace(/\^/g, "\\textasciicircum{}");
    return "% " + NOTE + "\n% Needs \\usepackage{booktabs}\n\\begin{tabular}{lrrrr}\n\\toprule\nResult & Count & Rate & 95\\% range & At least \\\\\n\\midrule\n" +
      tableRows().map(r => r.map(tex).join(" & ") + " \\\\").join("\n") + "\n\\bottomrule\n\\end{tabular}\n";
  }
  root.HSPaperTable = { asMarkdown, asLatex };
  async function copyText(text, what) {
    try { await navigator.clipboard.writeText(text); $("copied").textContent = what + " copied."; }
    catch (e) { $("copied").textContent = "Couldn't copy. Select the table and copy it by hand."; }
  }
  $("copyMd").addEventListener("click", () => copyText(asMarkdown(), "Markdown table"));
  $("copyTex").addEventListener("click", () => copyText(asLatex(), "LaTeX table"));

  $("go").addEventListener("click", run);
  $("example").addEventListener("click", () => {
    $("src").value = "Pen Transfer: ACT 15/20, SmolVLA 14/20, pi0.5 19/20\nObject Packing: ACT 2 of 20, pi0.5 10 of 20\nColor Sorting: ACT 0/20, Wall-X 9/20";
    $("tries").value = ""; $("plain").checked = false; run();
  });
  $("cmp").addEventListener("click", compareOne);
  $("all").addEventListener("click", compareAll);
  $("share").addEventListener("click", async () => {
    const url = location.origin + location.pathname + "#r=" + encodeURIComponent(encode(current));
    try { await navigator.clipboard.writeText(url); $("copied").textContent = "Copied."; }
    catch (e) { $("copied").textContent = url; }
  });
  $("arxiv").addEventListener("input", () => {
    const id = arxivId($("arxiv").value);
    $("arxivHint").innerHTML = id
      ? `Open <a href="https://arxiv.org/html/${id}" target="_blank" rel="noopener">the paper's HTML version</a> (or <a href="https://arxiv.org/abs/${id}" target="_blank" rel="noopener">its arXiv page</a>), copy the results table, and paste it below.`
      : "Your browser can't read arXiv pages directly, so paste the link to get quick links to the paper, then copy its results table.";
  });
  const h = location.hash.match(/^#r=(.+)$/);
  if (h) { const r = decode(h[1]); if (r.length) render(r); }
})(typeof window !== "undefined" ? window : globalThis);
