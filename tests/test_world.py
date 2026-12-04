"""The generated world meets the track rules and is actually solvable."""

import re
from pathlib import Path

import networkx as nx
import pytest

from generator.world import build_world
from scamgraph.models import IndicatorType as T, Relation

DOC_IP = re.compile(r"^(192\.0\.2|198\.51\.100|203\.0\.113)\.\d{1,3}$")


@pytest.fixture(scope="module", params=[42, 7, 2026])
def built(request):
    return build_world(request.param)


def test_size_and_structure(built):
    world, key, _ = built
    assert len(world.indicators) >= 300
    assert len(key.campaigns) >= 3
    assert len([k for k, v in key.decoys.items() if v]) >= 3


def test_synthetic_values_only(built):
    world, _, _ = built
    for ind in world.indicators:
        if ind.type == T.DOMAIN or ind.type == T.NAMESERVER:
            assert ind.value.endswith(".example"), ind.value
        if ind.type == T.IP:
            assert DOC_IP.match(ind.value), ind.value
        if ind.type == T.PHONE:
            assert ind.value.startswith("+91 55"), ind.value


def test_evidence_points_at_known_indicators(built):
    world, _, _ = built
    ids = {i.id for i in world.indicators}
    for ev in world.evidence:
        assert ev.subject in ids and ev.object in ids, ev.id


def test_every_campaign_is_one_connected_operation(built):
    """Ignoring shared infrastructure and warning pages, each campaign hangs together."""
    world, key, _ = built
    noisy = set(key.decoys["shared_kit"])
    graph = nx.Graph()
    for ev in world.evidence:
        if ev.relation is Relation.MENTIONS or ev.object in noisy:
            continue
        graph.add_edge(ev.subject, ev.object)
    for cid, members in key.campaigns.items():
        sub = graph.subgraph(members)
        assert nx.is_connected(sub), f"{cid} is fragmented"


def test_campaigns_do_not_overlap(built):
    _, key, _ = built
    seen = set()
    for members in key.campaigns.values():
        assert not seen & set(members)
        seen |= set(members)


def test_satellites_need_multi_step_chains(built):
    """Some campaign domains share no infrastructure with their campaign."""
    world, key, _ = built
    infra = {Relation.HOSTED_ON, Relation.USES_NAMESERVER, Relation.SERVES_CERT}
    for members in key.campaigns.values():
        members = set(members)
        detached = [d for d in members if d.startswith("domain:") and not any(
            ev.subject == d and ev.relation in infra and ev.object in members
            for ev in world.evidence)]
        assert len(detached) >= 3


def test_business_set_covers_required_cases(built):
    world, key, messages = built
    names = {c.name for c in world.registry.companies}
    assert len(names) >= 9
    assert any(c.status == "Struck Off" for c in world.registry.companies)
    assert len(messages) == len(key.business_verdicts) >= 6


def test_tool_never_reads_answer_key():
    package = Path(__file__).resolve().parent.parent / "scamgraph"
    for source in package.glob("*.py"):
        assert "answer_key" not in source.read_text(), source.name
