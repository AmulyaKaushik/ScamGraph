"""Score Part B against the answer key.

    python -m scoring                       # the committed world
    python -m scoring --fresh 42 7 2026     # freshly generated worlds (not tuned on)
    python -m scoring --fresh 1 2 3 --save  # also write results/part_b_scores.json

Each row also shows a naive baseline (every link counts) and the score after
injecting mistaken victim reports that bridge different campaigns.
"""

import argparse
import json
import statistics

from generator.world import build_world
from scamgraph.cluster import Clusterer
from scamgraph.config import ROOT
from scamgraph.graph import EvidenceGraph
from scamgraph.loader import load_world
from scamgraph.models import AnswerKey
from scoring.bcubed import score
from scoring.stress import inject_false_reports, naive_campaigns

KEY_PATH = ROOT / "answer_key" / "answer_key.json"
RESULTS_PATH = ROOT / "results" / "part_b_scores.json"
NOISE_LEVELS = (3, 10)


def predict(world) -> dict[str, list[str]]:
    return {c.id: c.members for c in Clusterer(EvidenceGraph(world)).campaigns()}


def evaluate(world, key: AnswerKey) -> dict:
    result = score(key, predict(world))
    result["naive_f1"] = score(key, naive_campaigns(world))["f1"]
    for n in NOISE_LEVELS:
        noisy = inject_false_reports(world, key, n, seed=key.seed)
        result[f"f1_with_{n}_false_reports"] = score(key, predict(noisy))["f1"]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="B-cubed scoring for Part B.")
    parser.add_argument("--fresh", type=int, nargs="*", help="score freshly generated worlds")
    parser.add_argument("--save", action="store_true", help=f"write {RESULTS_PATH.name}")
    args = parser.parse_args()

    runs = {}
    if args.fresh:
        for seed in args.fresh:
            world, key, _ = build_world(seed)
            runs[f"seed {seed}"] = evaluate(world, key)
    else:
        key = AnswerKey(**json.loads(KEY_PATH.read_text()))
        runs[f"committed (seed {key.seed})"] = evaluate(load_world(), key)

    noise_cols = [f"f1_with_{n}_false_reports" for n in NOISE_LEVELS]
    header = "  ".join(f"F1+{n}noise" for n in NOISE_LEVELS)
    print(f"{'world':<22} {'P':>6} {'R':>6} {'F1':>6}  found  decoys  naiveF1  {header}")
    for name, r in runs.items():
        noise = "  ".join(f"{r[c]:>10.3f}" for c in noise_cols)
        print(f"{name:<22} {r['precision']:>6.3f} {r['recall']:>6.3f} {r['f1']:>6.3f}  "
              f"{r['campaigns_found']}/{r['campaigns_planted']}  {r['decoys_pulled_in']:>6}  "
              f"{r['naive_f1']:>7.3f}  {noise}")
    if len(runs) > 1:
        cols = ["precision", "recall", "f1", "naive_f1", *noise_cols]
        means = {c: round(statistics.mean(r[c] for r in runs.values()), 4) for c in cols}
        runs["mean"] = means
        print(f"{'mean':<22} {means['precision']:>6.3f} {means['recall']:>6.3f} "
              f"{means['f1']:>6.3f}  {'':>13} {means['naive_f1']:>7.3f}  "
              + "  ".join(f"{means[c]:>10.3f}" for c in noise_cols))

    if args.save:
        RESULTS_PATH.parent.mkdir(exist_ok=True)
        RESULTS_PATH.write_text(json.dumps(runs, indent=2) + "\n")
        print(f"saved {RESULTS_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
