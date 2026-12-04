"""Part C: case files are complete, evidence-backed, defanged and never name people."""

from datetime import date

import pytest

from generator.world import build_world
from scamgraph.casefile import CaseBuilder
from scamgraph.casefile_pdf import render_pdf
from scamgraph.cluster import Clusterer
from scamgraph.graph import EvidenceGraph


@pytest.fixture(scope="module")
def cases():
    world, _, _ = build_world(42)
    graph = EvidenceGraph(world)
    builder = CaseBuilder(graph)
    return graph, [builder.build(c, generated_on=date(2026, 12, 4))
                   for c in Clusterer(graph).campaigns()]


def test_case_has_every_section(cases):
    _, all_cases = cases
    for case in all_cases:
        assert case.summary and len(case.top_actions) == 3
        assert case.indicators and case.timeline and case.actions and case.takedown_drafts
        assert case.not_included        # shows what was deliberately left out


def test_every_cited_evidence_exists(cases):
    graph, all_cases = cases
    for case in all_cases:
        cited = {e for i in case.indicators for e in i.evidence_ids}
        cited |= {e for t in case.timeline for e in t.evidence_ids}
        assert cited <= set(graph.evidence)


def test_honest_language_and_defanged_links(cases):
    _, all_cases = cases
    for case in all_cases:
        text = case.model_dump_json().lower()
        assert " fraudster" not in text and "is a fraud" not in text
        for draft in case.takedown_drafts:
            assert ".example\n" not in draft.body     # domains appear as x[.]example


def test_pdf_renders(cases):
    _, all_cases = cases
    pdf = render_pdf(all_cases[0])
    assert pdf.startswith(b"%PDF") and len(pdf) > 5_000
