"""Builds one page per rerun model from docs/replications/runs.csv. Add a row, run this, and the pages update.

python replication_pages.py
"""
import csv, html, os, re
from collections import defaultdict
from howsure import success_range, fisher_two_sided

DOCS = "docs"
NOTEBOOK = ("lerobot/diffusion_pusht", "lerobot/diffusion_pusht_keypoints", "lerobot/vqbet_pusht", "lerobot/act_aloha_sim_transfer_cube_human", "lerobot/act_aloha_sim_insertion_human")
CHARTS = {"lerobot/diffusion_pusht": ("/five-runs.png", "The five reruns of lerobot/diffusion_pusht as dots with their 95% ranges, next to the published 65.4%")}
STYLE = (lambda s: s[s.index('<link rel="preconnect"'):s.index("</head>")])(open(f"{DOCS}/how-many-trials/index.html").read())

def pct(x): return f"{x * 100:.1f}%".replace(".0%", "%")
def slug(model): return model.split("/")[1].lower()
def times(n): return {1: "once", 2: "twice"}.get(n, f"{n} times")

def page(model, runs):
    pk, pn, n = int(runs[0]["published_passed"]), int(runs[0]["published_tries"]), len(runs)
    k, tries = sum(int(r["passed"]) for r in runs), sum(int(r["tries"]) for r in runs)
    missed = sum(r["verdict"] != "matches" for r in runs)
    held = {1: "It matched.", 2: "Both matched."}.get(n, f"All {n} matched.") if not missed else f"{n - missed} matched, {missed} didn't."
    rows = "".join(f'<tr><td><a href="https://github.com/elanklatif-boop/howsure/issues/{r["plan"]}">Plan {r["plan"]}</a><br><span class="muted">{r["filed"]}<br>seed {r["seed"]}, {r["where"]}<br>{html.escape(r["run_by"])}</span></td>'
                   f'<td>{r["passed"]} of {r["tries"]}<br><span class="muted">{" to ".join(pct(x) for x in success_range(int(r["passed"]), int(r["tries"])))}</span></td>'
                   f'<td>{r["match_from"]} to {r["match_to"]}</td><td>{html.escape(r["verdict"])}<br><span class="muted">by chance {r["by_chance"]}</span></td>' f'</tr>\n' for r in runs)
    together = ""
    if n > 1:
        lo, hi = success_range(k, tries); p = fisher_two_sided(k, tries, pk, pn)
        together = (f"<h2>{'Both' if n == 2 else f'All {n}'} runs together</h2>\n<p>{k} of {tries}, which is {k / tries:.1%} ({lo:.1%} to {hi:.1%}). The published score is {pct(pk / pn)}. "
                    f"A gap this size would show up by chance about {round(p * 100)}% of the time.</p>\n<p class=\"muted\">Adding the runs together wasn't in any plan, so it's a hint and not a result.</p>\n")
    chart = f'<p><img src="{CHARTS[model][0]}" alt="{CHARTS[model][1]}" style="width:100%;border:1px solid var(--rule);border-radius:12px"></p>\n' if model in CHARTS else ""
    notes = " ".join(sorted({r["note"] for r in runs if r["note"]}))
    command = next((r["command"] for r in reversed(runs) if r["command"]), "")
    again = (f'<p>This model is in the <a href="/replications/">rerun notebook</a>. It takes about 10 minutes on a free Colab, with no robot. You file your plan first, and your result gets added here.</p>\n'
             if model in NOTEBOOK else f'<p>The plan linked in the table has the exact steps. If you rerun it, <a href="/plan/">file your plan first</a> and it gets added here.</p>\n')
    if command: again += f"<p>The last run used:</p>\n<pre><code>{html.escape(command)}</code></pre>\n"
    title = f"{model}: published {pct(pk / pn)}, rerun {times(n)}"
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | howsure</title>
<meta name="description" content="{model} has a published success rate of {pct(pk / pn)} ({pk} of {pn}). Rerun {times(n)} with the plan filed first: {k} of {tries} in total.">
<link rel="canonical" href="https://howsure.dev/replications/{slug(model)}/">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<meta property="og:title" content="{title}">
<meta property="og:url" content="https://howsure.dev/replications/{slug(model)}/">
<meta property="og:image" content="https://howsure.dev/og.png">
{STYLE}</head>
<body>
<main>
<header class="bar">
  <a class="name" href="/">howsure</a>
  <nav><a href="/tool/">Online tool</a><a class="button" href="/replications/">Rerun one yourself</a></nav>
</header>

<article>
<h1>{model}: does the published {pct(pk / pn)} hold up?</h1>
<p class="by">Elan Latif, updated December 2026</p>

<div class="short">
  <p><strong>Short answer:</strong> the published score is {pk} of {pn} ({pct(pk / pn)}) on {html.escape(runs[0]["task"])}. It has been rerun {times(n)}, with {"the plan" if n == 1 else "each plan"} filed before the run. {held}</p>
  <p class="muted">Model: <a href="https://huggingface.co/{model}">huggingface.co/{model}</a></p>
</div>
{chart}
<h2>The runs</h2>
<div class="wrap"><table>
  <thead><tr><th>Plan</th><th>Result</th><th>Matches if</th><th>Verdict</th></tr></thead>
  <tbody>
{rows}  </tbody>
</table></div>
<p>"By chance" is how often a gap this size from the published number would show up if nothing had changed. "Matches if" was written down before the run: every result where that is more than 5%. {notes}</p>
{together}
<h2>Rerun it yourself</h2>
{again}</article>

<footer>
  <p>howsure is open source under the MIT license. Made by <a href="/about/">Elan Latif</a> in New York. <a href="https://github.com/elanklatif-boop/howsure">GitHub</a></p>
</footer>
</main>
</body>
</html>
'''

models = defaultdict(list)
for r in csv.DictReader(open(f"{DOCS}/replications/runs.csv")): models[r["model"]].append(r)
for model, runs in models.items():
    os.makedirs(f"{DOCS}/replications/{slug(model)}", exist_ok=True)
    open(f"{DOCS}/replications/{slug(model)}/index.html", "w").write(page(model, runs))

# the list of model pages on the main reruns page, and the sitemap
links = "\n".join(f'  <li><a href="/replications/{slug(m)}/">{m}</a>, rerun {times(len(r))}</li>' for m, r in models.items())
main = open(f"{DOCS}/replications/index.html").read()
main = re.sub(r"<!-- models -->.*?<!-- /models -->", f"<!-- models -->\n<ul>\n{links}\n</ul>\n<!-- /models -->", main, flags=re.S)
open(f"{DOCS}/replications/index.html", "w").write(main)
site = open(f"{DOCS}/sitemap.xml").read()
for m in models:
    url = f"https://howsure.dev/replications/{slug(m)}/"
    if url not in site: site = site.replace("</urlset>", f"  <url><loc>{url}</loc><lastmod>2026-12-31</lastmod></url>\n</urlset>")
open(f"{DOCS}/sitemap.xml", "w").write(site)
print(len(models), "model pages built")
