"""Score Part D verdicts against the answer key: python -m scoring.kundli"""

import json

from scamgraph.config import ROOT, SAMPLES_DIR
from scamgraph.service import check_business

KEY_PATH = ROOT / "answer_key" / "answer_key.json"


def main() -> None:
    expected = json.loads(KEY_PATH.read_text())["business_verdicts"]
    messages = json.loads((SAMPLES_DIR / "business_messages.json").read_text(encoding="utf-8"))
    correct = 0
    for m in messages:
        report = check_business(m["text"])
        ok = report.verdict.value == expected[m["id"]]
        correct += ok
        print(f"{m['id']}  {'ok  ' if ok else 'MISS'}  {report.verdict.value:<22} "
              f"score {report.trust_score:>3}   {m['text'][:55]}")
    print(f"\n{correct}/{len(messages)} verdicts match the answer key")


if __name__ == "__main__":
    main()
