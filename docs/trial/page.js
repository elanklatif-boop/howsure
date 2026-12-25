// The buttons on howsure.dev/trial. The calculations are in trial.js.
(function () {
  "use strict";
  const T = window.HSTrial, $ = id => document.getElementById(id);
  let design = null, agreed = null;
  const read = () => ({ job: $("job").value, success: $("success").value, excluded: $("excluded").value, seller: $("seller").value, buyer: $("buyer").value,
    need: Number($("need").value) / 100, claim: Number($("claim").value) / 100, planned: $("planned").value });
  const para = (box, lines) => { box.textContent = ""; for (const l of lines) { const p = document.createElement("p"); p.textContent = l; box.append(p); } };

  function work() {
    const o = read(); design = T.design(o); agreed = null;
    $("printable").hidden = true;
    $("problems").hidden = !design.problems.length; $("problems").textContent = design.problems.join(" ");
    $("options").hidden = !!design.problems.length;
    if (design.problems.length) return;
    const { mine, fair, need, claim } = design;
    $("mineNote").hidden = !mine;
    if (mine) $("mineNote").textContent = !mine.enough
      ? `Your ${mine.tries} tries can't show ${T.pct(need)}. Even ${mine.tries} out of ${mine.tries} isn't enough: it takes ${design.cleanRun} in a row with no failures.`
      : `Your ${mine.tries} tries can work with ${T.fails(mine.failures)}. A robot that really is at ${T.pct(claim)} would pass ${T.share(mine.goodPasses)} of the time${mine.goodPasses < 0.8 ? ", so a good robot could easily fail by bad luck" : ""}.`;
    $("fairNote").hidden = !fair;
    if (fair) para($("fairNote"), [`${fair.tries} tries, pass with ${T.fails(fair.failures)}.`,
      `A robot that really is at ${T.pct(claim)} passes ${T.share(fair.goodPasses)} of the time. One that is only at ${T.pct(need)} passes ${T.share(fair.badPasses)} of the time.`]);
    if (fair) $("fairNote").firstChild.style.fontWeight = "700";
    $("choose").textContent = "";
    const add = (label, trial, quiet) => { const b = document.createElement("button"); b.textContent = label; if (quiet) b.className = "quiet"; b.addEventListener("click", () => agree(trial)); $("choose").append(b); };
    if (fair) add(`Use ${fair.tries} tries`, fair);
    if (mine && mine.enough && !(fair && fair.tries === mine.tries)) add(`Use my ${mine.tries} tries`, mine, !!fair);
    $("options").scrollIntoView({ block: "start" });
  }

  function agree(trial) {
    agreed = T.agreement(read(), trial);
    const list = $("agreeList"); list.textContent = "";
    for (const line of agreed.text.split("\n").slice(1, -1)) {
      const at = line.indexOf(": "), dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = line.slice(0, at); dd.textContent = line.slice(at + 2); list.append(dt, dd);
    }
    $("print").textContent = agreed.fingerprint; $("resultPart").hidden = true; $("ran").value = agreed.tries; $("failed").value = "";
    $("printable").hidden = false; $("sheetTitle").scrollIntoView({ block: "start" });
  }

  $("work").addEventListener("click", work);
  $("example").addEventListener("click", () => {
    const v = { job: "Pick one item from the bin and put it in the right box", success: "Right box, item not damaged, nobody stepped in", excluded: "The bin was empty before the robot moved",
      seller: "Example Robots (made up)", buyer: "Example Warehouse (made up)", need: "90", claim: "98", planned: "20" };
    for (const k in v) $(k).value = v[k];
    work();
  });
  $("printIt").addEventListener("click", () => window.print());
  $("copyIt").addEventListener("click", async () => {
    const result = $("resultPart").hidden ? "" : `\n\nResult: ${$("resultHead").textContent}\n${[...$("resultLines").children].map(p => p.textContent).join("\n")}`;
    try { await navigator.clipboard.writeText(`${agreed.text}\nFingerprint: ${agreed.fingerprint}${result}`); $("copied").textContent = "Copied."; }
    catch (e) { $("copied").textContent = "Your browser blocked copying. Select the sheet and copy it by hand."; }
  });
  $("judge").addEventListener("click", () => {
    const num = id => $(id).value.trim() === "" ? NaN : Number($(id).value);
    const r = T.report(agreed, num("ran"), num("failed"));
    $("result").className = "result " + r.kind; $("resultHead").textContent = r.head; para($("resultLines"), r.lines);
    $("resultPart").hidden = false; $("resultPart").scrollIntoView({ block: "center" });
  });
  for (const id of ["job", "success", "excluded", "seller", "buyer", "need", "claim", "planned"])
    $(id).addEventListener("input", () => { $("options").hidden = true; $("printable").hidden = true; });
})();
