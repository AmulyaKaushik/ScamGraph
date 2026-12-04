"""Baselines and stress tests, to show the score is earned and where it breaks."""

import random
from datetime import date

import networkx as nx

from scamgraph.models import AnswerKey, Evidence, EvidenceSource, Relation, World


def naive_campaigns(world: World) -> dict[str, list[str]]:
    """What a naive tool does: every observed link counts, components are campaigns."""
    g = nx.Graph()
    for ev in world.evidence:
        g.add_edge(ev.subject, ev.object)
    big = [c for c in nx.connected_components(g) if len(c) >= 5]
    return {f"N{i}": sorted(c) for i, c in enumerate(big)}


def inject_false_reports(world: World, key: AnswerKey, count: int, seed: int = 0) -> World:
    """Add `count` mistaken victim reports tying a phone from one campaign to a
    UPI ID from another, as happens when a victim misremembers a number."""
    rng = random.Random(seed)
    campaigns = list(key.campaigns.values())
    extra = []
    for n in range(count):
        a, b = rng.sample(campaigns, 2)
        phone = rng.choice([m for m in a if m.startswith("phone:")])
        upi = rng.choice([m for m in b if m.startswith("upi:")])
        extra.append(Evidence(
            id=f"ev-noise-{n:03d}", source=EvidenceSource.REPORT,
            relation=Relation.PHONE_LINKED_UPI, subject=phone, object=upi,
            observed_at=date(2026, 9, 1), detail="injected stress-test report"))
    return world.model_copy(update={"evidence": world.evidence + extra})
