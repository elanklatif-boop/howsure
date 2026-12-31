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

def shell(title, description, path, article):
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | howsure</title>
<meta name="description" content="{description}">
<link rel="canonical" href="https://howsure.dev{path}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<meta property="og:title" content="{title}">
<meta property="og:url" content="https://howsure.dev{path}">
<meta property="og:image" content="https://howsure.dev/og.png">
{STYLE}</head>
<body>
<main>
<header class="bar">
  <a class="name" href="/">howsure</a>
  <nav><a href="/tool/">Online tool</a><a class="button" href="/replications/">Rerun one yourself</a></nav>
</header>

{article}

<footer>
  <p>howsure is open source under the MIT license. Made by <a href="/about/">Elan Latif</a> in New York. <a href="https://github.com/elanklatif-boop/howsure">GitHub</a></p>
</footer>
</main>
</body>
</html>
'''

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
    return shell(title, f"{model} has a published success rate of {pct(pk / pn)} ({pk} of {pn}). Rerun {times(n)} with the plan filed first: {k} of {tries} in total.",
                 f"/replications/{slug(model)}/", f'''<article>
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
{again}</article>''')

models = defaultdict(list)
for r in csv.DictReader(open(f"{DOCS}/replications/runs.csv")): models[r["model"]].append(r)
for model, runs in models.items():
    os.makedirs(f"{DOCS}/replications/{slug(model)}", exist_ok=True)
    open(f"{DOCS}/replications/{slug(model)}/index.html", "w").write(page(model, runs))

# the write-up: the five checkpoints LeRobot converted to a new file format on 30 November 2026
CONVERTED = {"lerobot/diffusion_pusht": (327, 500), "lerobot/diffusion_pusht_keypoints": (355, 500), "lerobot/vqbet_pusht": (319, 500),
             "lerobot/act_aloha_sim_transfer_cube_human": (415, 500), "lerobot/act_aloha_sim_insertion_human": (103, 500)}

def converted():
    rows, episodes, done, low = "", 0, 0, []
    for model, (pk, pn) in CONVERTED.items():
        runs = models.get(model, [])
        k, tries = sum(int(r["passed"]) for r in runs), sum(int(r["tries"]) for r in runs)
        card = f"{pk / pn:.1%}<br><span class=\"muted\" style=\"white-space:nowrap\">{pk} of {pn}</span>"
        if not runs:
            rows += f'<tr><td style="overflow-wrap:anywhere"><a href="https://huggingface.co/{model}">{slug(model)}</a></td><td>{card}</td><td class="muted">not rerun yet</td><td></td></tr>\n'
            continue
        lo, hi = success_range(k, tries); p = fisher_two_sided(k, tries, pk, pn)
        episodes += tries; done += 1
        if p < 0.1: low.append((model, k, tries, p))
        rows += (f'<tr><td style="overflow-wrap:anywhere"><a href="/replications/{slug(model)}/">{slug(model)}</a></td><td>{card}</td>'
                 f'<td style="white-space:nowrap">{k / tries:.1%}<br><span class="muted">{k} of {tries}<br>{lo:.1%} to {hi:.1%}</span></td><td>{round(p * 100)}%</td></tr>\n')
    model, k, tries, p = low[0]; pk, pn = CONVERTED[model]
    return shell("LeRobot converted 5 checkpoints to a new format. I reran them.",
                 f"Five LeRobot example checkpoints were converted to a new file format on 30 November 2026. {done} of the five rerun in simulation, {episodes:,} episodes, each plan filed first.",
                 "/replications/converted/", f"""<article>
<h1>LeRobot converted 5 checkpoints to a new format. I reran them.</h1>
<p class="by">Elan Latif, January 2027</p>

<div class="short">
  <p><strong>Short answer:</strong> on 30 November 2026 the LeRobot team moved five of its example checkpoints to a new file format. I have rerun {'all five' if done == len(CONVERTED) else f'{done} of the five'} in simulation, {episodes:,} episodes in total, with each plan filed before the run. {done - len(low)} of them sit close to their published scores. {model} came in under its published score in every one of its {len(models[model])} runs. That is a hint and not a result.</p>
</div>

<h2>The five checkpoints</h2>
<div class="wrap"><table>
  <thead><tr><th>Checkpoint</th><th>Card says</th><th>My reruns</th><th>By chance</th></tr></thead>
  <tbody>
{rows}  </tbody>
</table></div>
<p>All five are under lerobot/ on Hugging Face. "My reruns" adds up every run of that checkpoint. "By chance" is how often a gap this size from the published number would show up if nothing had changed. Each checkpoint's name links to its own page, with every run and the plan that was filed first.</p>

<h2>What the conversion was</h2>
<p>Each of the five model pages on Hugging Face has a change dated 30 November 2026 called "Migrate checkpoint to LeRobot policy processors". The <a href="https://huggingface.co/lerobot/diffusion_pusht/discussions/4">note on the diffusion_pusht one</a> says every learned number was kept exactly, and that it was checked by loading the model and running one successful episode.</p>
<p>That check answers "does it still load and run". It can't answer "did the success rate move", because one episode can't show that. I haven't found another check with enough episodes to say anything about it, so these reruns are my attempt at one.</p>

<h2>The one that looks different</h2>
<p>{model} is published at {pk / pn:.1%} ({pk} of {pn}). My {len(models[model])} runs add up to {k} of {tries}, which is {k / tries:.1%}. A gap this size would show up by chance about {round(p * 100)}% of the time.</p>
<p><img src="/five-runs.png" alt="{CHARTS[model][1]}" style="width:100%;border:1px solid var(--rule);border-radius:12px"></p>
<p>Three reasons not to read too much into it:</p>
<ul>
  <li>Adding the runs together wasn't in any plan. Each run had its own plan, and all but one of them matched.</li>
  <li>The published score was measured on an older LeRobot. Mine ran on 0.7.1. So the library and the simulator changed too, not only the file format.</li>
  <li>{round(p * 100)}% is right on the line. One more run could move it either way.</li>
</ul>

<h2>What would settle it</h2>
<p>Run the original files (revision 84a7c23, still linked from the model card) on the LeRobot version they were made for, and the converted files on the current version, 500 episodes each, with the plan filed first. I haven't done that yet. I've <a href="https://huggingface.co/lerobot/diffusion_pusht/discussions/5">asked on the model page</a> what should be kept the same between the two.</p>

<h2>If you rerun the keypoints one</h2>
<p>On LeRobot 0.7.1 the command on the diffusion_pusht_keypoints model card only works for one batch. With recording off it stops with "This environment exposes no RGB observation". With recording on it stops at the second batch with a FileExistsError. What works is recording on and every episode in one batch:</p>
<pre><code>lerobot-eval --policy.path=lerobot/diffusion_pusht_keypoints --env.type=pusht --env.obs_type=environment_state_agent_pos --eval.recording=true --eval.use_async_envs=false --eval.n_episodes=100 --eval.batch_size=100</code></pre>
<p class="muted">The second-batch problem is already fixed in LeRobot's newer code.</p>

<h2>Rerun one yourself</h2>
<p>All five are in the <a href="/replications/">rerun notebook</a>. It takes about 10 minutes on a free Colab, with no robot. You file your plan first, and your result gets added to that checkpoint's page.</p>
</article>""")

os.makedirs(f"{DOCS}/replications/converted", exist_ok=True)
open(f"{DOCS}/replications/converted/index.html", "w").write(converted())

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
