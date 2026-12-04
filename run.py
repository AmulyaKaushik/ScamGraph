"""One-command start: python run.py"""

import argparse
import os

import uvicorn

from scamgraph.loader import world_exists


def main() -> None:
    parser = argparse.ArgumentParser(description="Start ScamGraph.")
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--regenerate", action="store_true", help="rebuild the world first")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    if args.regenerate or not world_exists():
        from generator.__main__ import generate
        stats = generate(args.seed)
        print(f"Generated world (seed {args.seed}): {stats['indicators']} indicators")

    print(f"ScamGraph running at http://{args.host}:{args.port}")
    uvicorn.run("scamgraph.api:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
