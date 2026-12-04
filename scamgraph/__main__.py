"""Command line: python -m scamgraph pivot <seed> [--json]"""

import argparse
import sys

from scamgraph.service import get_pivoter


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


def main() -> int:
    parser = argparse.ArgumentParser(prog="scamgraph")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pivot", help="map everything connected to one indicator")
    p.add_argument("seed", help="domain, URL, UPI ID or phone number")
    p.add_argument("--json", action="store_true")
    p.add_argument("--show-rejected", type=int, default=10)
    p.set_defaults(func=cmd_pivot)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
