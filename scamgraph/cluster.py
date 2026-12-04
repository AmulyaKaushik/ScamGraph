"""Part B: group indicators into campaigns and profile each one.

Same principles as the pivot engine:
  * shared infrastructure (hubs) and warning-page mentions never join anything;
  * hosting links are split by time, so a recycled IP does not join the
    operation that used it before with the sites that use it after;
  * a group only counts as a campaign if it carries scam signals
    (victim reports), so ordinary small businesses stay unassigned.
Components are then checked with community detection, so a single weak
bridge cannot fuse two well-separated operations.
"""

import re
from collections import Counter, defaultdict
from datetime import date

import networkx as nx
from pydantic import BaseModel

from scamgraph.graph import RELATION_WEIGHT, TIME_BOUND, EvidenceGraph
from scamgraph.models import EvidenceSource, IndicatorType, Relation

MIN_CAMPAIGN_SIZE = 5
SLICE = "~period"           # suffix for time-sliced infrastructure nodes
SPLIT_MIN_SIDE = 6          # communities smaller than this are not split off
SPLIT_MAX_CUT = 0.15        # split only if the bridge carries <15% of the smaller side's weight

SCAM_TYPES = [  # keyword in page title/text -> scam type, checked in order
    (r"challan|traffic fine|licence", "Fake e-challan payment"),
    (r"\bkyc\b|account will be blocked", "Bank KYC update"),
    (r"parcel|courier|customs", "Courier held at customs"),
    (r"task|earn daily|vip level", "Part-time task job"),
    (r"loan|credit|processing charge", "Instant loan app"),
]

INJECTION = re.compile(r"ignore (all )?(previous|prior) instructions|note to automated", re.I)


class CampaignProfile(BaseModel):
    id: str
    scam_type: str
    size: int
    counts: dict[str, int]
    active_from: date
    active_to: date
    domains: list[str]
    upi_ids: list[str]
    phones: list[str]
    key_infrastructure: list[str]   # most-shared operator-owned indicators
    victim_reports: int
    evidence_ids: list[str]         # sample of the evidence holding the campaign together
    flagged_pages: list[str]        # pages with text aimed at automated tools
    members: list[str]


class Clusterer:
    def __init__(self, graph: EvidenceGraph):
        self.g = graph

    # --- graph construction --------------------------------------------------

    def _time_slices(self, infra: str, domains: list[str]) -> dict[str, str]:
        """Split an infrastructure node into one node per period of overlapping use."""
        ordered = sorted(domains, key=lambda d: self.g.indicators[d].first_seen)
        slices, current_end, n = {}, None, 0
        for d in ordered:
            ind = self.g.indicators[d]
            if current_end is not None and ind.first_seen > current_end:
                n += 1
                current_end = None
            current_end = max(current_end or ind.last_seen, ind.last_seen)
            slices[d] = infra if n == 0 else f"{infra}{SLICE}{n}"
        return slices

    def affinity_graph(self) -> nx.Graph:
        g = nx.Graph()
        time_bound_users: dict[str, list[str]] = defaultdict(list)
        for ev in self.g.evidence.values():
            if ev.relation in TIME_BOUND:
                time_bound_users[ev.object].append(ev.subject)
        slice_of = {infra: self._time_slices(infra, sorted(set(users)))
                    for infra, users in time_bound_users.items()}

        for ev in self.g.evidence.values():
            if ev.relation is Relation.MENTIONS:
                continue
            a, b = ev.subject, ev.object
            if self.g.is_hub(a) or self.g.is_hub(b):
                continue
            if ev.relation in TIME_BOUND:
                b = slice_of[b][a]
            weight = RELATION_WEIGHT[ev.relation] * min(self.g.specificity(ev.subject),
                                                        self.g.specificity(ev.object))
            if g.has_edge(a, b):
                g[a][b]["weight"] = 1 - (1 - g[a][b]["weight"]) * (1 - weight)
                g[a][b]["evidence"].append(ev.id)
            else:
                g.add_edge(a, b, weight=weight, evidence=[ev.id])
        return g

    # --- clustering ----------------------------------------------------------

    def _split_weak_bridges(self, g: nx.Graph, nodes: set[str]) -> list[set[str]]:
        if len(nodes) < 2 * SPLIT_MIN_SIDE:
            return [nodes]
        sub = g.subgraph(nodes)
        # Subgraph views and Louvain iterate over sets of strings, whose order
        # changes between runs. A graph with integer labels in sorted order
        # makes the result reproducible.
        order = sorted(nodes)
        index = {n: i for i, n in enumerate(order)}
        numbered = nx.Graph()
        numbered.add_nodes_from(range(len(order)))
        for u in order:
            for v, data in sorted(g[u].items()):
                if v in index and index[u] < index[v]:
                    numbered.add_edge(index[u], index[v], weight=data["weight"])
        parts = [{order[i] for i in part} for part in nx.community.louvain_communities(
            numbered, weight="weight", seed=0, resolution=0.5)]
        if len(parts) < 2:
            return [nodes]
        # Merge back any community that is strongly tied to the rest.
        groups = [set(p) for p in sorted(parts, key=lambda p: (-len(p), min(p)))]
        merged = [groups[0]]
        for part in groups[1:]:
            for target in merged:
                cut = nx.cut_size(sub, part, target, weight="weight")
                inner = sub.subgraph(part).size(weight="weight") or 1e-9
                if len(part) < SPLIT_MIN_SIDE or cut / inner >= SPLIT_MAX_CUT:
                    target |= part
                    break
            else:
                merged.append(part)
        return merged

    def clusters(self) -> list[set[str]]:
        g = self.affinity_graph()
        groups = []
        for component in nx.connected_components(g):
            for part in self._split_weak_bridges(g, component):
                members = {node.split(SLICE)[0] for node in part}   # undo time slices
                groups.append(members)
        return groups

    def campaigns(self) -> list[CampaignProfile]:
        reported = {ev.subject for ev in self.g.evidence.values()
                    if ev.source is EvidenceSource.REPORT}
        reported |= {ev.object for ev in self.g.evidence.values()
                     if ev.source is EvidenceSource.REPORT}

        candidates = [c for c in self.clusters()
                      if len(c) >= MIN_CAMPAIGN_SIZE and c & reported]
        # An indicator split across time slices belongs to the scam side.
        owner: dict[str, int] = {}
        for i, members in enumerate(candidates):
            for m in members:
                owner.setdefault(m, i)
        candidates = [{m for m in members if owner[m] == i} for i, members in enumerate(candidates)]
        candidates.sort(key=lambda c: (-len(c), min(c)))
        return [self.profile(f"K{i}", members, reported) for i, members in
                enumerate(candidates, start=1)]

    # --- profiles ------------------------------------------------------------

    def profile(self, cid: str, members: set[str], reported: set[str]) -> CampaignProfile:
        inds = [self.g.indicators[m] for m in sorted(members)]
        by_type = defaultdict(list)
        for ind in inds:
            by_type[ind.type].append(ind.value)

        internal = [ev for ev in self.g.evidence.values()
                    if ev.subject in members and ev.object in members]
        reports = sum(1 for ev in internal if ev.source is EvidenceSource.REPORT)

        infra = [m for m in members if self.g.indicators[m].type
                 not in (IndicatorType.DOMAIN, IndicatorType.UPI, IndicatorType.PHONE)]
        usage = Counter(ev.object for ev in internal if ev.object in infra)
        key_infra = [self.g.indicators[i].value for i, _ in usage.most_common(5)]

        texts = [self.g.pages[d].title + " " + self.g.pages[d].text
                 for d in members if d in self.g.pages]
        flagged = sorted(self.g.indicators[d].value for d in members
                         if d in self.g.pages and INJECTION.search(self.g.pages[d].text))

        strongest = sorted(internal, key=lambda ev: -RELATION_WEIGHT[ev.relation])
        return CampaignProfile(
            id=cid, scam_type=self._scam_type(texts), size=len(members),
            counts={t.value: len(v) for t, v in by_type.items()},
            # Window from the scam domains themselves: shared or recycled
            # infrastructure can outlive the operation.
            active_from=min(i.first_seen for i in inds if i.type is IndicatorType.DOMAIN),
            active_to=max(i.last_seen for i in inds if i.type is IndicatorType.DOMAIN),
            domains=sorted(by_type[IndicatorType.DOMAIN]),
            upi_ids=sorted(by_type[IndicatorType.UPI]),
            phones=sorted(by_type[IndicatorType.PHONE]),
            key_infrastructure=key_infra, victim_reports=reports,
            evidence_ids=[ev.id for ev in strongest[:10]],
            flagged_pages=flagged, members=sorted(members),
        )

    @staticmethod
    def _scam_type(texts: list[str]) -> str:
        votes = Counter()
        for text in texts:
            for pattern, label in SCAM_TYPES:
                if re.search(pattern, text, re.I):
                    votes[label] += 1
                    break
        return votes.most_common(1)[0][0] if votes else "Unclassified"
