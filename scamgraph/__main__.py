"""Command line: python -m scamgraph pivot <seed> [--json]"""

import argparse
import sys
from pathlib import Path

from scamgraph.casefile_pdf import render_pdf
from scamgraph.pivot import resolve_seed
from scamgraph.service import (
    build_case, campaign_of, check_business, get_campaigns, get_graph, get_pivoter,
)


def cmd_pivot(args) -> int:
    try:
        result = get_pivoter().run(args.seed)
    except KeyError as exc:
        print(exc.args[0], file=sys.stderr)
        return 1
    if args.json:
        print(result.model_dump_json(indent=2))
        return 0
    print(f"Seed: {result.seed_value}  ({len(result.links)} links, {result.elapsed_ms} ms)\n")
    for link in result.links:
        print(f"  {link.confidence:.2f} {link.level:<6} {link.type.value:<10} {link.value}")
        print(f"       {link.reason}")
    if result.rejected:
        print(f"\nNot linked ({len(result.rejected)}): {result.rejected_counts}")
        for rej in result.rejected[: args.show_rejected]:
            print(f"  - {rej.value}: {rej.reason} [{rej.evidence_id}]")
    return 0


def cmd_campaigns(args) -> int:
    profiles = get_campaigns()
    if args.json:
        print("[" + ",\n".join(p.model_dump_json(indent=2) for p in profiles) + "]")
        return 0
    for p in profiles:
        print(f"{p.id}  {p.scam_type}  ({p.size} indicators, "
              f"{p.active_from} to {p.active_to}, {p.victim_reports} victim reports)")
        print(f"    {p.counts}")
        print(f"    domains:  {', '.join(p.domains[:4])}{' ...' if len(p.domains) > 4 else ''}")
        print(f"    UPI IDs:  {', '.join(p.upi_ids)}")
        print(f"    phones:   {', '.join(p.phones)}")
        print(f"    key infra: {', '.join(p.key_infrastructure)}")
        if p.flagged_pages:
            print(f"    pages with text aimed at automated tools (treated as data): "
                  f"{', '.join(p.flagged_pages)}")
        print()
    return 0


def cmd_case(args) -> int:
    target = args.target
    if not any(c.id == target for c in get_campaigns()):
        indicator = resolve_seed(get_graph(), target)
        target = campaign_of(indicator) if indicator else None
        if target is None:
            print(f"{args.target} is not a campaign ID or part of any campaign.", file=sys.stderr)
            return 1
    case = build_case(target)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{case.case_id}.json").write_text(case.model_dump_json(indent=2) + "\n")
    (out / f"{case.case_id}.pdf").write_bytes(render_pdf(case))
    print(f"{case.title}\n{case.summary}\n")
    for i, action in enumerate(case.top_actions, start=1):
        print(f"  {i}. {action}")
    print(f"\nWrote {out / case.case_id}.pdf and .json")
    return 0


def cmd_kundli(args) -> int:
    report = check_business(args.text)
    if args.json:
        print(report.model_dump_json(indent=2))
        return 0
    print(f"{report.verdict.value}  (trust score {report.trust_score}/100)")
    print(f"{report.explanation}\n")
    for f in report.findings:
        source = f"  [{f.source}]" if f.source else ""
        print(f"  {f.status:<12} {f.field}: {f.detail}{source}")
    return 0


def cmd_investigate(args) -> int:
    from scamgraph.agent import Investigator

    run = Investigator().run(args.seed)
    print(f"Mode: {run.mode}  ({run.duration_s}s)  {run.note}\n")
    for i, step in enumerate(run.steps, start=1):
        print(f"  step {i}: {step.tool}({step.arguments}) -> {step.summary}")
    print(f"\n{run.report}\n")
    if run.removed_sentences:
        print("Removed by the evidence guard:")
        for s in run.removed_sentences:
            print(f"  - {s.text}  ({s.reason})")
    if args.save:
        out = Path(args.save)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(run.model_dump_json(indent=2) + "\n")
        print(f"\nSaved {out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="scamgraph")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pivot", help="map everything connected to one indicator")
    p.add_argument("seed", help="domain, URL, UPI ID or phone number")
    p.add_argument("--json", action="store_true")
    p.add_argument("--show-rejected", type=int, default=10)
    p.set_defaults(func=cmd_pivot)
    c = sub.add_parser("campaigns", help="group indicators into campaigns")
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_campaigns)
    k = sub.add_parser("case", help="write the case file (PDF + JSON) for a campaign")
    k.add_argument("target", help="campaign ID (e.g. K1) or any indicator in it")
    k.add_argument("--out", default="output")
    k.set_defaults(func=cmd_case)
    b = sub.add_parser("kundli", help="verify a business name or pasted message")
    b.add_argument("text")
    b.add_argument("--json", action="store_true")
    b.set_defaults(func=cmd_kundli)
    a = sub.add_parser("investigate", help="AI investigator (Groq) with evidence guard")
    a.add_argument("seed")
    a.add_argument("--save", help="write the run to this JSON file")
    a.set_defaults(func=cmd_investigate)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
