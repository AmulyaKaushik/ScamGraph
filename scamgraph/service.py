"""Lazily built, process-wide evidence graph."""

from functools import lru_cache

from scamgraph.graph import EvidenceGraph
from scamgraph.loader import load_world
from scamgraph.pivot import Pivoter


@lru_cache(maxsize=1)
def get_graph() -> EvidenceGraph:
    return EvidenceGraph(load_world())


def get_pivoter() -> Pivoter:
    return Pivoter(get_graph())
