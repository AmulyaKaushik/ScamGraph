"""One-command start: python run.py"""

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Start ScamGraph.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    print(f"ScamGraph running at http://{args.host}:{args.port}")
    uvicorn.run("scamgraph.api:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
