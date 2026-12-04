"""Part A scoring: pivot from seeds inside each true campaign and compare with the answer key.

    python -m scoring.pivot

Precision: of the indicators the pivot links (shared infrastructure excluded),
how many truly belong to the seed's campaign. Recall: how much of the campaign
the pivot reaches. Only this scorer reads the answer key; the tool never does.
"""

import json
import statistics
import time
from pathlib import Path

from scamgraph.service import get_graph, get_pivoter

ANSWER_KEY = Path(__file__).resolve().parents[1] / "answer_key" / "answer_key.json"
SEED_TYPES = ("domain:", "upi:", "phone:")
SEEDS_PER_CAMPAIGN = 8


def main() -> None:
    truth = json.loads(ANSWER_KEY.read_text(encoding="utf-8"))["campaigns"]
    graph, pivoter = get_graph(), get_pivoter()
    precision, recall, millis = [], [], []
    for campaign_id, members in sorted(truth.items()):
        members = set(members)
        seeds = sorted(m for m in members if m.startswith(SEED_TYPES))[:SEEDS_PER_CAMPAIGN]
        for seed in seeds:
            started = time.perf_counter()
            result = pivoter.run(graph.indicators[seed].value)
            millis.append((time.perf_counter() - started) * 1000)
            found = {link.id for link in result.links if not link.shared}
            expected = members - {seed}
            hits = len(found & expected)
            precision.append(hits / len(found) if found else 1.0)
            recall.append(hits / len(expected))
        print(f"{campaign_id}: {len(seeds)} seeds")
    print(f"\n{len(precision)} pivots  precision {statistics.mean(precision):.3f} "
          f"(min {min(precision):.3f})  recall {statistics.mean(recall):.3f} "
          f"(min {min(recall):.3f})  median {statistics.median(millis):.1f} ms")


if __name__ == "__main__":
    main()
