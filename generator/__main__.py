"""Generate the fictional world: python -m generator [--seed 42]"""

import argparse
import json
from collections import Counter
from pathlib import Path

from generator.world import build_world
from scamgraph.config import ROOT, SAMPLES_DIR, WORLD_DIR

ANSWER_KEY_PATH = ROOT / "answer_key" / "answer_key.json"


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def generate(seed: int = 42, world_dir: Path = WORLD_DIR, key_path: Path = ANSWER_KEY_PATH,
             samples_dir: Path = SAMPLES_DIR) -> dict:
    world, key, messages = build_world(seed)
    dump = lambda items: [i.model_dump(mode="json") for i in items]  # noqa: E731

    write_json(world_dir / "indicators.json", dump(world.indicators))
    write_json(world_dir / "evidence.json", dump(world.evidence))
    write_json(world_dir / "pages.json", dump(world.pages))
    write_json(world_dir / "registry.json", world.registry.model_dump(mode="json"))
    write_json(samples_dir / "business_messages.json", dump(messages))
    write_json(key_path, key.model_dump(mode="json"))

    stats = {
        "seed": seed,
        "indicators": len(world.indicators),
        "by_type": dict(Counter(i.type.value for i in world.indicators)),
        "evidence": len(world.evidence),
        "campaigns": {cid: len(m) for cid, m in key.campaigns.items()},
        "decoys": {kind: len(m) for kind, m in key.decoys.items()},
        "businesses": len({c.name for c in world.registry.companies}
                          | {g.legal_name for g in world.registry.gst}) + 1,  # +1: no-record firm
    }
    write_json(world_dir / "manifest.json", stats)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the fictional scam world.")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    print(json.dumps(generate(args.seed), indent=2))


if __name__ == "__main__":
    main()
