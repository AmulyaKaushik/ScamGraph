"""Part A: pivots find the operation, explain every link and resist decoys."""

import pytest

from generator.world import build_world
from scamgraph.graph import EvidenceGraph
from scamgraph.pivot import Pivoter, resolve_seed

SEEDABLE = ("domain:", "upi:", "phone:")


@pytest.fixture(scope="module", params=[42, 7, 2026])
def setup(request):
    world, key, _ = build_world(request.param)
    graph = EvidenceGraph(world)
    return graph, Pivoter(graph), key


def seeds_for(members):
    return [m for m in members if m.startswith(SEEDABLE)]


def test_recovers_campaign_from_any_seed(setup):
    _, pivoter, key = setup
    for members in key.campaigns.values():
        for seed in seeds_for(members):
            result = pivoter.run(seed)
            found = {link.id for link in result.links if not link.shared} | {seed}
            assert len(found & set(members)) / len(members) >= 0.8, seed
            assert found <= set(members), f"{seed} pulled in {found - set(members)}"


def test_decoys_are_never_linked(setup):
    _, pivoter, key = setup
    decoys = {d for items in key.decoys.values() for d in items}
    for members in key.campaigns.values():
        for seed in seeds_for(members)[:5]:
            linked = {link.id for link in pivoter.run(seed).links if not link.shared}
            assert not linked & decoys


def test_shared_hosting_does_not_fan_out(setup):
    _, pivoter, key = setup
    seed = next(d for d in key.decoys["shared_hosting"])
    result = pivoter.run(seed)
    assert len([link for link in result.links if not link.shared]) < 10
    assert result.rejected_counts.get("shared_only", 0) > 10


def test_every_link_is_explained_with_real_evidence(setup):
    graph, pivoter, key = setup
    seed = seeds_for(key.campaigns["C1"])[0]
    for link in pivoter.run(seed).links:
        assert link.reason and link.path
        assert 0 < link.confidence <= 0.99
        assert all(step.evidence_id in graph.evidence for step in link.path)


def test_fast_enough(setup):
    _, pivoter, key = setup
    for seed in seeds_for(key.campaigns["C2"]):
        assert pivoter.run(seed).elapsed_ms < 10_000


def test_seed_formats_are_normalised(setup):
    graph, _, key = setup
    domain = next(d for d in key.campaigns["C1"] if d.startswith("domain:"))
    value = domain.split(":", 1)[1]
    defanged = "hxxps://" + value.replace(".", "[.]") + "/pay"
    assert resolve_seed(graph, defanged) == domain
    phone = next(p for p in key.campaigns["C1"] if p.startswith("phone:"))
    assert resolve_seed(graph, phone.split(":", 1)[1].replace(" ", "")) == phone
