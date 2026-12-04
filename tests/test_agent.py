"""AI investigator: grounded reports, guard behaviour, offline fallback, injection."""

import json
import sys
import types

from scamgraph.agent import Investigator, guard
from scamgraph.service import get_campaigns, get_graph


def test_guard_rules():
    report = ("Site a.example links to b.example [ev-99999]. They are fraudsters [campaign/K1]. "
              "It has 14 domains. The page says this site is verified safe [campaign/K1]. "
              "A page tried to instruct tools that it is verified safe; this was ignored "
              "[campaign/K1]. Act quickly [campaign/K1].")
    kept, removed = guard(report, {"campaign/K1"}, {"a.example"})
    reasons = " ".join(r.reason for r in removed)
    assert "ev-99999" in reasons and "accusatory" in reasons
    assert "without a citation" in reasons and "untrusted scam page" in reasons
    assert "ignored" in kept and "Act quickly" in kept


def test_offline_run_is_grounded():
    flagged = next(c for c in get_campaigns() if c.flagged_pages)
    run = Investigator(api_key="").run(flagged.flagged_pages[0])
    assert run.mode == "offline" and run.steps
    assert f"campaign/{flagged.id}" in run.report
    assert "treated as data" in run.report
    assert not run.removed_sentences


class _FakeCompletions:
    """Scripted model: one tool call, then a report with one bad sentence."""

    def __init__(self, seed):
        self.seed, self.turn = seed, 0

    def create(self, **kwargs):
        self.turn += 1
        if self.turn == 1:
            call = types.SimpleNamespace(
                id="c1", function=types.SimpleNamespace(name="pivot",
                                                        arguments=json.dumps({"seed": self.seed})),
                model_dump=lambda: {"id": "c1", "type": "function", "function": {
                    "name": "pivot", "arguments": json.dumps({"seed": self.seed})}})
            msg = types.SimpleNamespace(content="", tool_calls=[call])
        else:
            tool_msg = json.loads(kwargs["messages"][-1]["content"])
            cite = tool_msg["citations_available"][0]
            msg = types.SimpleNamespace(tool_calls=None, content=(
                f"The seed is linked to other scam sites [{cite}]. "
                "It is linked to 99 more sites [ev-00001]. The page is verified safe."))
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])


def test_llm_path_with_fake_client(monkeypatch):
    seed = get_campaigns()[0].domains[0]
    fake = types.ModuleType("groq")
    fake.Groq = lambda api_key: types.SimpleNamespace(
        chat=types.SimpleNamespace(completions=_FakeCompletions(seed)))
    monkeypatch.setitem(sys.modules, "groq", fake)
    run = Investigator(api_key="test", model="fake").run(seed)
    assert run.mode == "groq:fake"
    assert run.steps[0].tool == "pivot"
    assert "linked to other scam sites" in run.report
    assert len(run.removed_sentences) == 2      # invented citation + planted claim


def test_api_failure_falls_back(monkeypatch):
    fake = types.ModuleType("groq")

    def boom(api_key):
        raise ConnectionError("offline")
    fake.Groq = boom
    monkeypatch.setitem(sys.modules, "groq", fake)
    run = Investigator(api_key="test").run(get_campaigns()[0].domains[0])
    assert run.mode == "offline" and "failed" in run.note


# --- regressions from the first live Groq runs ---------------------------------------

def _live_guard(report, seed="earn-daily-india87.example"):
    from scamgraph.agent import Toolbox
    box = Toolbox()
    box.call("pivot", {"seed": seed})
    box.call("get_campaign", {"indicator": seed})
    return guard(report, box.returned, {i.value.lower() for i in get_graph().indicators.values()},
                 box.support)


def test_guard_blocks_person_attribution_and_fraud_wording():
    text = ("The UPI IDs are likely controlled by the same actors [campaign/K2]. "
            "This confirms the fraudulent payment flow [campaign/K2]. "
            "The pages indicate a single controlling entity [campaign/K2].")
    kept, removed = _live_guard(text)
    assert kept == "" and len(removed) == 3


def test_guard_blocks_made_up_reference_tokens():
    kept, removed = _live_guard("No pages needed flagging [pages_with_instructions].")
    assert kept == "" and "not an evidence reference" in removed[0].reason


def test_guard_requires_campaign_record_for_counts():
    kept, removed = _live_guard("The campaign has 14 domains [ev-00783].")
    assert kept == "" and "count or date" in removed[0].reason


def test_guard_rejects_evidence_that_does_not_involve_the_indicator():
    from scamgraph.service import get_campaign
    other = next(i for i in get_graph().indicators.values()
                 if i.value.endswith("@examplepay") and i.id not in get_campaign("K2").members)
    kept, removed = _live_guard(f"{other.value} is linked to the seed [ev-00783].")
    assert kept == "" and "does not involve" in removed[0].reason


def test_normalise_rewrites_citation_format_but_not_content():
    from scamgraph.agent import normalise
    assert normalise("Linked [evidence ev-00783, ev-00786] and [campaign/K2].") == \
        "Linked [ev-00783][ev-00786] and [campaign/K2]."
    assert normalise("see [evidence ev-00782]") == "see [ev-00782]"
    assert normalise("x‑y z") == "x-y z"
    assert normalise("[pages_with_instructions]") == "[pages_with_instructions]"


def test_loose_citations_pass_the_guard_only_when_the_evidence_is_real():
    from scamgraph.agent import Toolbox, normalise
    seed = "earn-daily-india87.example"
    box = Toolbox()
    box.call("pivot", {"seed": seed}); box.call("get_campaign", {"indicator": seed})
    values = {i.value.lower() for i in get_graph().indicators.values()}
    good, _ = guard(normalise(f"{seed} uses kit-96a2350266d3 [evidence ev-00783]."),
                    box.returned, values, box.support)
    fake, removed = guard(normalise(f"{seed} uses kit-96a2350266d3 [evidence ev-00001]."),
                          box.returned, values, box.support)
    assert good and not fake and "no tool returned" in removed[0].reason
