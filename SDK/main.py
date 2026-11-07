"""
SDK/main.py - מריץ את אותו תרחיש על גרסת ה-SDK וכותב קובץ תוצאות באותו פורמט.

    python SDK/main.py --scenario scenario.json --out results/sdk.json

ההבדלים מ-API/main.py:
  * רץ על ה-login של Claude Code. ANTHROPIC_API_KEY נמחק מהסביבה של התהליך,
    אחרת החיוב עובר למפתח (דרישת התרגיל).
  * אסינכרוני (async) - כי ה-SDK עובד ככה.
  * שורות קוד: סופרים את ההערות "# replaces: X" בקבצי SDK/.
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")               # עברית ואימוג'י גם ב-PowerShell
sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent import SDKAgent, MODEL, EFFORT, ROOT        # noqa: E402
from shared import measure                             # noqa: E402

HARNESS_PARTS = ["loop", "tools", "history", "memory", "context", "compaction", "caching", "tokens"]


def log(msg: str) -> None:
    print(f"[SDK/main.py] {msg}")


async def run(scenario: dict, data_dir: Path, mode: str) -> list[dict]:
    turns = []
    for session in scenario["sessions"]:
        log(f"===== session {session['name']} (new agent, state loaded from disk) =====")
        async with SDKAgent(data_dir, mode) as agent:          # מופע חדש לכל סשן
            for turn in session["turns"]:
                log(f"--- {turn['id']}: {turn['text']}")
                rec = await agent.ask(turn["text"], label=turn["id"])
                print(f"\n🤖 {rec['answer']}\n")
                turns.append({"session": session["name"], "id": turn["id"], "text": turn["text"], **rec})
    return turns


def count_sdk_loc() -> dict:
    total = {p: 0 for p in HARNESS_PARTS}
    for f in (ROOT / "SDK").glob("*.py"):
        for part, n in measure.count_replaces(f).items():
            total[part] = total.get(part, 0) + n
    return total


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--data", default=str(ROOT / "results" / "sdk_data"))
    ap.add_argument("--live", action="store_true", help="search the internet instead of the fixed snapshot")
    args = ap.parse_args()

    if os.environ.pop("ANTHROPIC_API_KEY", None):
        log("ANTHROPIC_API_KEY was set - removed for this run, so billing goes to your Claude Code login")

    scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
    data_dir = Path(args.data)
    measure.clean_state(data_dir, ROOT / "fixtures", live=args.live)
    mode = "live" if args.live else "snapshot"

    turns = asyncio.run(run(scenario, data_dir, mode))

    results = measure.build_results(
        version="sdk", model=MODEL, effort=EFFORT, mode=mode, turns=turns,
        checks=measure.run_checks(scenario["checks"], data_dir, turns),
        loc=count_sdk_loc(),
    )
    results["totals"]["sdk_reported_cost_usd"] = round(sum(t["sdk_reported_cost_usd"] for t in turns), 5)
    measure.write_results(results, Path(args.out))


if __name__ == "__main__":
    main()
