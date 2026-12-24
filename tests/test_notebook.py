"""Checks notebooks/replicate.ipynb outside Colab: shell lines are skipped and the eval run is replaced by a made-up result file.
Run: python tests/test_notebook.py"""
import contextlib, io, json, os, sys, types, shutil, urllib.parse, tempfile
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

def fails(cell, env, **forms):
    try: run(cell, dict(env), **forms)
    except AssertionError as e: return str(e)
    raise SystemExit(f"cell {cell + 1} should have stopped with {forms}")

work = tempfile.mkdtemp(); os.chdir(work)
for checkpoint, seed, wins, expect, band in (("lerobot/diffusion_pusht", 2026, 59, "MATCHES", (55, 75)), ("lerobot/vqbet_pusht", 2027, 65, "MATCHES", (53, 74)),
                                              ("lerobot/vqbet_pusht", 40001, 41, "DOESN'T MATCH", (53, 74)), ("lerobot/diffusion_pusht", 40002, 76, "DOESN'T MATCH", (55, 75))):
    for GPU in (True, False):
        env = {}
        # the real seeds 2026 and 2027 are below the notebook's floor, so test them with the floor check relaxed
        if seed < 10000: codes_backup = codes[0]; codes[0] = codes[0].replace("10000 <= SEED", "1 <= SEED")
        run(0, env, CHECKPOINT=checkpoint, SEED=seed, YOUR_NAME="Elan Latif")
        if seed < 10000: codes[0] = codes_backup
        run(1, env)
        assert (env["LOW"], env["HIGH"]) == band, (env["LOW"], env["HIGH"])
        link = env["FILE_LINK"]; q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
        assert q["title"][0].startswith(f"Test plan: replicate {checkpoint} on PushT (100 episodes, seed {seed}") and q["body"][0] == env["PLAN_TEXT"] and len(link) < 2000
        assert "Planned by: Elan Latif" in env["PLAN_TEXT"] and shown and "Click here to file this plan" in shown[-1]
        assert "paste the link" in fails(2, env, PLAN_URL="") and "paste the link" in fails(2, env, PLAN_URL="https://github.com/elanklatif-boop/howsure/issues/new")
        run(2, env, PLAN_URL=" https://github.com/elanklatif-boop/howsure/issues/31 ")
        run(3, env); assert env["DEVICE"] == ("cuda" if GPU else "cpu")
        run(4, env)
        assert env["COMMAND"] == f"lerobot-eval --policy.path={checkpoint} --env.type=pusht --eval.n_episodes=100 --eval.batch_size=25 --seed={seed} --policy.device={env['DEVICE']} --output_dir=outputs/replication_{seed}"
        os.makedirs(env["OUT"]); json.dump({"per_episode": [{"episode_ix": i, "success": i < wins, "sum_reward": 1.0, "seed": seed + i} for i in range(100)]}, open(env["OUT"] + "/eval_info.json", "w"))
        assert "already run" in fails(4, env)
        run(5, env)
        assert expect in env["VERDICT"] and f"Result: {wins} of 100 succeeded" in env["RESULT"] and env["COMMAND"] in env["RESULT"], env["RESULT"]
        assert ("(GPU)" if GPU else "(CPU)") in env["RESULT"]
        if seed == 2026 and GPU: first = env["RESULT"]
        if seed == 2027 and not GPU: second = env["RESULT"]
        shutil.rmtree("outputs")
# the two real replications come out word for word as they were posted
assert "Result: 59 of 100 succeeded (95% range 49.2% to 68.1%)." in first and "about 25% of the time" in first and "(59% vs 65.4%)" in first
assert "Result: 65 of 100 succeeded (95% range 55.3% to 73.6%)." in second and "about 91% of the time" in second and "55.3% to 73.6%" in second
# 500 episodes: the band tightens and the plan and command follow
GPU = True; env = {}; run(0, env, CHECKPOINT="lerobot/diffusion_pusht", SEED=500000, YOUR_NAME="", EPISODES=500); run(1, env)
assert (env["LOW"], env["HIGH"]) == (296, 356) and "exactly 500 episodes, seed 500000" in env["PLAN_TEXT"] and "(500 episodes, seed 500000" in urllib.parse.unquote(env["FILE_LINK"])
run(2, env, PLAN_URL="https://github.com/elanklatif-boop/howsure/issues/40"); run(3, env); run(4, env); assert "--eval.n_episodes=500 " in env["COMMAND"]
os.makedirs(env["OUT"]); json.dump({"per_episode": [{"episode_ix": i, "success": i < 272, "sum_reward": 1.0, "seed": i} for i in range(500)]}, open(env["OUT"] + "/eval_info.json", "w"))
run(5, env); assert "DOESN'T MATCH" in env["VERDICT"] and "Result: 272 of 500 succeeded" in env["RESULT"] and "296 to 356 of 500" in env["RESULT"]
shutil.rmtree("outputs")
assert "Pick 100 or 500" in fails(0, {}, CHECKPOINT="lerobot/vqbet_pusht", SEED=50000, YOUR_NAME="", EPISODES=250)
# a wrong episode count is called out
env = {}; run(0, env, CHECKPOINT="lerobot/vqbet_pusht", SEED=50000, YOUR_NAME=""); GPU = True; run(1, env); run(2, env, PLAN_URL="https://github.com/elanklatif-boop/howsure/issues/9"); run(3, env); run(4, env)
os.makedirs(env["OUT"]); json.dump({"per_episode": [{"episode_ix": i, "success": True, "sum_reward": 1.0, "seed": i} for i in range(60)]}, open(env["OUT"] + "/eval_info.json", "w"))
run(5, env); assert "NOT THE PLAN" in env["VERDICT"] and "Planned by" not in env["PLAN_TEXT"]
# bad seeds and checkpoints are refused in plain words
for bad in (0, 2026, 8888, 9999, 1000000):
    assert "from 10000 to 999999" in fails(0, {}, CHECKPOINT="lerobot/vqbet_pusht", SEED=bad, YOUR_NAME="")
# pressing play out of order gets one plain sentence, not a NameError
def stops(cell, env, **forms):
    try: run(cell, dict(env), **forms)
    except SystemExit as e: return str(e)
    raise SystemExit(f"cell {cell + 1} should have stopped")
assert "Run step 1 first" in stops(1, {})
assert "Run steps 1 and 2 first" in stops(2, {}, PLAN_URL="https://github.com/elanklatif-boop/howsure/issues/9")
assert "Run steps 1 to 4 first" in stops(4, {})
assert "Run step 5 first" in stops(5, {"os": os})
env = {}; run(0, env, CHECKPOINT="lerobot/vqbet_pusht", SEED=50001, YOUR_NAME=""); run(1, env); run(2, env, PLAN_URL="https://github.com/elanklatif-boop/howsure/issues/9"); run(3, env); run(4, env)
assert "did not finish" in stops(5, env)
# once a seed has run, its plan can't be filed again or swapped for a later one
os.makedirs(env["OUT"])
assert "can't be filed now" in stops(1, env)
assert "can't change now" in stops(2, env, PLAN_URL="https://github.com/elanklatif-boop/howsure/issues/10")
assert "go to step 6" in fails(4, env)
# the two-arm ALOHA checkpoints: their own simulator settings, the converter named in the plan, and the converted copy is what runs
for checkpoint, name, task, band, wins, expect in (("lerobot/act_aloha_sim_transfer_cube_human", "ALOHA transfer cube", "AlohaTransferCube-v0", (75, 90), 74, "DOESN'T MATCH"),
                                                    ("lerobot/act_aloha_sim_insertion_human", "ALOHA insertion", "AlohaInsertion-v0", (12, 29), 12, "MATCHES")):
    GPU = False; env = {}; run(0, env, CHECKPOINT=checkpoint, SEED=60000, YOUR_NAME=""); run(1, env)
    assert (env["LOW"], env["HIGH"]) == band and f"on the {name} simulator" in env["PLAN_TEXT"] and "migrate_policy_normalization" in env["PLAN_TEXT"] and len(env["FILE_LINK"]) < 2000
    run(2, env, PLAN_URL="https://github.com/elanklatif-boop/howsure/issues/9")
    short = checkpoint.split("/")[1]
    assert "converter did not finish" in stops(3, env)
    os.makedirs(f"converted/{short}"); open(f"converted/{short}/policy_preprocessor.json", "w").close()
    run(3, env); run(4, env)
    assert env["COMMAND"] == f"aloha_env/bin/lerobot-eval --policy.path=converted/{short} --env.type=aloha --env.task={task} --eval.n_episodes=100 --eval.batch_size=10 --seed=60000 --policy.device=cpu --output_dir=outputs/replication_60000"
    os.makedirs(env["OUT"]); json.dump({"per_episode": [{"episode_ix": i, "success": i < wins, "sum_reward": 1.0, "seed": i} for i in range(100)]}, open(env["OUT"] + "/eval_info.json", "w"))
    run(5, env); assert env["VERDICT"].startswith(expect) and f"is {checkpoint} after LeRobot's own converter" in env["RESULT"]
    shutil.rmtree("outputs")
assert "Run step 1 first" in stops(3, {})
print("All notebook checks passed.")
