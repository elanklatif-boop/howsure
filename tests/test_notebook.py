"""Checks notebooks/replicate.ipynb outside Colab: shell lines are skipped and the eval run is replaced by a made-up result file.
Run: python tests/test_notebook.py"""
import contextlib, hashlib, io, json, os, sys, types, shutil, urllib.error, urllib.parse, urllib.request, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
nb = json.load(open(os.path.join(ROOT, "notebooks", "replicate.ipynb"), encoding="utf-8"))
assert nb["nbformat"] == 4 and all(c["cell_type"] in ("code", "markdown") for c in nb["cells"])
codes = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
assert len(codes) == 6
sys.path.insert(0, ROOT)
shown = []
ipd = types.ModuleType("IPython.display"); ipd.HTML = lambda s: s; ipd.display = lambda s: shown.append(s)
sys.modules.setdefault("IPython", types.ModuleType("IPython")); sys.modules["IPython.display"] = ipd
torch = types.ModuleType("torch"); torch.cuda = types.SimpleNamespace(is_available=lambda: GPU); sys.modules["torch"] = torch

def run(cell, env, **forms):
    src = codes[cell]
    for k, v in forms.items():   # fill in the Colab form boxes
        lines = src.splitlines()
        hit = [i for i, l in enumerate(lines) if l.startswith(k + " = ") and "#@param" in l]
        assert len(hit) == 1, (k, hit)
        lines[hit[0]] = f"{k} = {v!r}"
        src = "\n".join(lines)
    src = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("!"))
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(src, f"cell{cell + 1}", "exec"), env)

# a pretend GitHub: issue number -> the plan filed there
ISSUES = {}
def fake_github(url, timeout=None):
    n = int(url.split("/")[-1])
    if n == 999: raise urllib.error.HTTPError(url, 403, "rate limit", {}, None)
    if n not in ISSUES: raise urllib.error.HTTPError(url, 404, "not found", {}, None)
    return io.BytesIO(json.dumps(ISSUES[n]).encode())
urllib.request.urlopen = fake_github
LINK = "https://github.com/elanklatif-boop/howsure/issues/"
def seed_of(plan_id): return 10000 + int(hashlib.sha256(str(plan_id).encode()).hexdigest(), 16) % 990000
def file_plan(env, number, plan_id=7000000000, state="open"):
    ISSUES[number] = {"id": plan_id, "state": state, "body": env["PLAN_TEXT"].replace("\n", "\r\n")}
    return LINK + str(number)

def fails(cell, env, **forms):
    try: run(cell, dict(env), **forms)
    except AssertionError as e: return str(e)
    raise SystemExit(f"cell {cell + 1} should have stopped with {forms}")

work = tempfile.mkdtemp(); os.chdir(work)
for checkpoint, plan_id, wins, expect, band in (("lerobot/diffusion_pusht", 7185949242, 59, "MATCHES", (55, 75)), ("lerobot/vqbet_pusht", 7244222437, 65, "MATCHES", (53, 74)),
                                                 ("lerobot/vqbet_pusht", 7268670799, 41, "DOESN'T MATCH", (53, 74)), ("lerobot/diffusion_pusht", 7308406143, 76, "DOESN'T MATCH", (55, 75))):
    for GPU in (True, False):
        env = {}; run(0, env, CHECKPOINT=checkpoint, YOUR_NAME="Elan Latif"); run(1, env)
        assert (env["LOW"], env["HIGH"]) == band, (env["LOW"], env["HIGH"])
        link = env["FILE_LINK"]; q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
        assert q["title"][0] == f"Test plan: replicate {checkpoint} on PushT (100 episodes, seed set by this issue)" and q["body"][0] == env["PLAN_TEXT"] and len(link) < 2000
        assert "Planned by: Elan Latif" in env["PLAN_TEXT"] and shown and "Click here to file this plan" in shown[-1]
        assert "SEED" not in env, "nobody can know the seed before the plan is filed"
        assert "paste the link" in fails(2, env, PLAN_URL="") and "paste the link" in fails(2, env, PLAN_URL=LINK + "new")
        run(2, env, PLAN_URL=f" {file_plan(env, 31, plan_id)}/ ")
        seed = env["SEED"]; assert seed == seed_of(plan_id) and 10000 <= seed <= 999999
        run(3, env); assert env["DEVICE"] == ("cuda" if GPU else "cpu")
        run(4, env)
        assert env["COMMAND"] == f"lerobot-eval --policy.path={checkpoint} --env.type=pusht --eval.n_episodes=100 --eval.batch_size=25 --seed={seed} --policy.device={env['DEVICE']} --output_dir=outputs/replication_{seed}"
        os.makedirs(env["OUT"]); json.dump({"per_episode": [{"episode_ix": i, "success": i < wins, "sum_reward": 1.0, "seed": seed + i} for i in range(100)]}, open(env["OUT"] + "/eval_info.json", "w"))
        assert "already run" in fails(4, env)
        run(5, env)
        assert expect in env["VERDICT"] and f"Result: {wins} of 100 succeeded" in env["RESULT"] and env["COMMAND"] in env["RESULT"], env["RESULT"]
        assert ("(GPU)" if GPU else "(CPU)") in env["RESULT"] and f"seed {seed} (set by plan id {plan_id})" in env["RESULT"]
        if wins == 59 and GPU: first = env["RESULT"]
        if wins == 65 and not GPU: second = env["RESULT"]
        shutil.rmtree("outputs")
# the two real replications come out word for word as they were posted
assert "Result: 59 of 100 succeeded (95% range 49.2% to 68.1%)." in first and "about 25% of the time" in first and "(59% vs 65.4%)" in first
assert "Result: 65 of 100 succeeded (95% range 55.3% to 73.6%)." in second and "about 91% of the time" in second and "55.3% to 73.6%" in second
# 500 episodes: the band tightens and the plan and command follow
GPU = True; env = {}; run(0, env, CHECKPOINT="lerobot/diffusion_pusht", YOUR_NAME="", EPISODES=500); run(1, env)
assert (env["LOW"], env["HIGH"]) == (296, 356) and "exactly 500 episodes, one run" in env["PLAN_TEXT"] and "(500 episodes, seed set by this issue)" in urllib.parse.unquote(env["FILE_LINK"])
run(2, env, PLAN_URL=file_plan(env, 40)); run(3, env); run(4, env); assert "--eval.n_episodes=500 " in env["COMMAND"]
os.makedirs(env["OUT"]); json.dump({"per_episode": [{"episode_ix": i, "success": i < 272, "sum_reward": 1.0, "seed": i} for i in range(500)]}, open(env["OUT"] + "/eval_info.json", "w"))
run(5, env); assert "DOESN'T MATCH" in env["VERDICT"] and "Result: 272 of 500 succeeded" in env["RESULT"] and "296 to 356 of 500" in env["RESULT"]
shutil.rmtree("outputs")
assert "Pick 100 or 500" in fails(0, {}, CHECKPOINT="lerobot/vqbet_pusht", YOUR_NAME="", EPISODES=250)
# a wrong episode count is called out
env = {}; run(0, env, CHECKPOINT="lerobot/vqbet_pusht", YOUR_NAME=""); run(1, env); run(2, env, PLAN_URL=file_plan(env, 9)); run(3, env); run(4, env)
os.makedirs(env["OUT"]); json.dump({"per_episode": [{"episode_ix": i, "success": True, "sum_reward": 1.0, "seed": i} for i in range(60)]}, open(env["OUT"] + "/eval_info.json", "w"))
run(5, env); assert "NOT THE PLAN" in env["VERDICT"] and "Planned by" not in env["PLAN_TEXT"]
shutil.rmtree("outputs")
# pressing play out of order gets one plain sentence, not a NameError
def stops(cell, env, **forms):
    try: run(cell, dict(env), **forms)
    except SystemExit as e: return str(e)
    raise SystemExit(f"cell {cell + 1} should have stopped")
assert "Run step 1 first" in stops(1, {})
assert "Run steps 1 and 2 first" in stops(2, {}, PLAN_URL=LINK + "9")
assert "Run steps 1 to 4 first" in stops(4, {})
assert "Run step 5 first" in stops(5, {"os": os})
env = {}; run(0, env, CHECKPOINT="lerobot/vqbet_pusht", YOUR_NAME=""); run(1, env)
# step 3 only takes a plan that exists, says the same thing as step 2 and isn't finished
assert "no plan at that link" in stops(2, env, PLAN_URL=LINK + "12345")
other = {}; run(0, other, CHECKPOINT="lerobot/diffusion_pusht", YOUR_NAME=""); run(1, other)
assert "isn't the one from step 2" in stops(2, env, PLAN_URL=file_plan(other, 10))
assert "One run per plan" in stops(2, env, PLAN_URL=file_plan(env, 11, state="closed"))
# if GitHub doesn't answer, the id can be typed in and gives the same seed
assert "PLAN_ID box" in stops(2, env, PLAN_URL=LINK + "999")
typed = dict(env); run(2, typed, PLAN_URL=LINK + "999", PLAN_ID=7000000000)
run(2, env, PLAN_URL=file_plan(env, 9)); assert env["SEED"] == typed["SEED"]
# a second plan gets a different seed, and plans filed one after the other don't share starting positions
seeds = sorted(seed_of(7000000000 + i) for i in range(20)); assert min(b - a for a, b in zip(seeds, seeds[1:])) > 500
run(3, env)
# changing the choices after filing stops the run, with or without pressing play on step 2 again
for again in (False, True):
    sly = dict(env); run(0, sly, CHECKPOINT="lerobot/diffusion_pusht", YOUR_NAME="")
    if again: run(1, sly)
    assert "changed after the plan was filed" in stops(4, sly)
sly = dict(env); run(0, sly, CHECKPOINT="lerobot/vqbet_pusht", YOUR_NAME="", EPISODES=500); assert "changed after the plan was filed" in stops(4, sly)
run(4, env)
assert "did not finish" in stops(5, env)
os.makedirs(env["OUT"]); assert "go to step 6" in fails(4, env)
# changing them after the run stops the verdict
open(env["OUT"] + "/eval_info.json", "w").write("{}")
sly = dict(env); run(0, sly, CHECKPOINT="lerobot/diffusion_pusht", YOUR_NAME=""); run(1, sly); assert "changed after the run" in stops(5, sly)
shutil.rmtree("outputs")
# the two-arm ALOHA checkpoints: their own simulator settings and Python, and the plan says the files were converted after the published score
for checkpoint, name, task, band, wins, expect in (("lerobot/act_aloha_sim_transfer_cube_human", "ALOHA transfer cube", "AlohaTransferCube-v0", (75, 90), 74, "DOESN'T MATCH"),
                                                    ("lerobot/act_aloha_sim_insertion_human", "ALOHA insertion", "AlohaInsertion-v0", (12, 29), 12, "MATCHES")):
    GPU = False; env = {}; run(0, env, CHECKPOINT=checkpoint, YOUR_NAME=""); run(1, env)
    assert (env["LOW"], env["HIGH"]) == band and f"on the {name} simulator" in env["PLAN_TEXT"] and "converted this checkpoint" in env["PLAN_TEXT"] and len(env["FILE_LINK"]) < 2000
    run(2, env, PLAN_URL=file_plan(env, 9)); seed = env["SEED"]
    run(3, env); run(4, env)
    assert env["COMMAND"] == f"aloha_env/bin/lerobot-eval --policy.path={checkpoint} --env.type=aloha --env.task={task} --eval.use_async_envs=false --eval.n_episodes=100 --eval.batch_size=10 --seed={seed} --policy.device=cpu --output_dir=outputs/replication_{seed}"
    os.makedirs(env["OUT"]); json.dump({"per_episode": [{"episode_ix": i, "success": i < wins, "sum_reward": 1.0, "seed": i} for i in range(100)]}, open(env["OUT"] + "/eval_info.json", "w"))
    run(5, env); assert env["VERDICT"].startswith(expect)
    shutil.rmtree("outputs")
# the keypoints checkpoint: its own PushT settings, and every plan now says the files were converted
GPU = True; env = {}; run(0, env, CHECKPOINT="lerobot/diffusion_pusht_keypoints", YOUR_NAME=""); run(1, env)
assert (env["LOW"], env["HIGH"]) == (61, 80) and "71.0% success over 500 episodes (355 of 500)" in env["PLAN_TEXT"] and "converted this checkpoint" in env["PLAN_TEXT"]
run(2, env, PLAN_URL=file_plan(env, 10)); run(3, env); run(4, env)
assert "--env.type=pusht --env.obs_type=environment_state_agent_pos --eval.recording=true --eval.use_async_envs=false --eval.n_episodes=100 --eval.batch_size=100 " in env["COMMAND"] and env["COMMAND"].startswith("lerobot-eval ")
shutil.rmtree("outputs", ignore_errors=True)
env = {}; run(0, env, CHECKPOINT="lerobot/vqbet_pusht", YOUR_NAME=""); run(1, env); assert "converted this checkpoint" in env["PLAN_TEXT"]
assert "Run step 1 first" in stops(3, {})
print("All notebook checks passed.")
