"""Part B: campaigns are recovered, decoys stay out, results are reproducible."""

import pytest

from generator.world import build_world
from scamgraph.cluster import Clusterer
from scamgraph.graph import EvidenceGraph
from scoring.bcubed import bcubed, score
from scoring.stress import inject_false_reports, naive_campaigns


@pytest.fixture(scope="module", params=[42, 7, 2026])
def built(request):
    return build_world(request.param)


def predict(world):
    return {c.id: c.members for c in Clusterer(EvidenceGraph(world)).campaigns()}


def test_bcubed_known_values():
    truth = {"a": "X", "b": "X", "c": "Y"}
    assert bcubed(truth, truth)["f1"] == 1.0
    merged = bcubed(truth, {"a": "1", "b": "1", "c": "1"})
    assert merged["recall"] == 1.0 and merged["precision"] < 1.0


def test_recovers_planted_campaigns(built):
    world, key, _ = built
    result = score(key, predict(world))
    assert result["f1"] >= 0.95
    assert result["campaigns_found"] == len(key.campaigns)
    assert result["decoys_pulled_in"] == 0


def test_naive_baseline_is_fooled(built):
    world, key, _ = built
    assert score(key, naive_campaigns(world))["f1"] < 0.5


def test_survives_false_reports(built):
    world, key, _ = built
    noisy = inject_false_reports(world, key, 5, seed=key.seed)
    assert score(key, predict(noisy))["f1"] >= 0.9


def test_profiles_name_scam_type_and_flag_injection(built):
    world, key, _ = built
    profiles = Clusterer(EvidenceGraph(world)).campaigns()
    assert {p.scam_type for p in profiles} == set(key.campaign_themes.values())
    flagged = {page for p in profiles for page in p.flagged_pages}
    assert {d.split(":", 1)[1] for d in key.injection_pages} <= flagged
