"""
Turn Adam de Bloois's ArmnetBench failure atlas into a file howsure can read.

    python get_atlas.py
    python howsure.py report atlas_runs.csv

It downloads runs.jsonl from huggingface.co/datasets/axiomrobotics/armnetbench-failure-atlas
(255 real SO-101 stacking runs) and writes atlas_runs.csv with the columns
brain, success, reason.

Success comes from ArmnetBench's own verdict for each run. The failure reason comes
from Adam's AI labeler (the first step it marked as failed).
"""

import argparse
import csv
import json
import urllib.request

URL = "https://huggingface.co/datasets/axiomrobotics/armnetbench-failure-atlas/resolve/main/runs.jsonl"


def first_failure(run):
    for step in run.get("steps") or []:
        if step.get("outcome") == "failure":
            return step.get("failure_type") or "other"
    return "(not labeled)"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="use a runs.jsonl file you already have instead of downloading")
    parser.add_argument("--output", default="atlas_runs.csv")
    args = parser.parse_args()

    if args.input:
        with open(args.input, encoding="utf-8") as f:
            text = f.read()
    else:
        print("Downloading the failure atlas...")
        with urllib.request.urlopen(URL, timeout=60) as r:
            text = r.read().decode("utf-8")

    runs = [json.loads(line) for line in text.splitlines() if line.strip()]
    written = 0
    with open(args.output, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["brain", "success", "reason", "episode"])
        for run in runs:
            ok = run.get("armnet_verdict") == "successful"
            w.writerow([run.get("policy", "unknown"), 1 if ok else 0, "" if ok else first_failure(run), run.get("episode_index", "")])
            written += 1
    print(f"Wrote {written} runs to {args.output}.")
    print(f"Next: uv run python howsure.py report {args.output}")


if __name__ == "__main__":
    main()
