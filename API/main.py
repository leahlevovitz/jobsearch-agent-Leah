"""
main.py - מריץ את התרחיש על גרסת ה-API וכותב קובץ תוצאות.

    python API/main.py --scenario scenario.json --out results/api.json

1. מצב נקי: מוחק את תיקיית הנתונים של הריצה (results/api_data/)
2. מעתיק את "צילום" המשרות הקבוע (fixtures/) -> אותן משרות בדיוק כמו ב-SDK
   (--live: מחפש באינטרנט במקום)
3. לכל סשן - סוכן *חדש* שטוען את המצב מהדיסק. לכל פנייה - agent.ask()
4. בדיקות pass/fail + ספירת שורות קוד (shared/measure.py - משותף ל-API ול-SDK)
5. כותב את קובץ התוצאות

מפתח: רק ממשתנה הסביבה ANTHROPIC_API_KEY. לעולם לא בקוד.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")              # עברית ואימוג'י גם ב-PowerShell
sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent import Agent, MODEL, EFFORT, ROOT          # noqa: E402
from harness.compaction import DEFAULT_THRESHOLD      # noqa: E402
from shared import measure                            # noqa: E402

HARNESS_FILES = ["loop", "tools", "history", "memory", "context", "compaction", "caching", "tokens"]


def log(msg: str) -> None:
    print(f"[main.py] {msg}")


def make_client():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("[main.py] ANTHROPIC_API_KEY is not set. In PowerShell: $env:ANTHROPIC_API_KEY = \"sk-ant-...\"")
    import truststore                                 # תעודות האבטחה של Windows (אנטי-וירוס שבודק HTTPS)
    truststore.inject_into_ssl()
    import anthropic                                  # רק כאן - הבדיקות לא צריכות את החבילה
    return anthropic.Anthropic()


def run(scenario: dict, client, data_dir: Path, mode: str, compact_threshold: int) -> list[dict]:
    turns = []
    for session in scenario["sessions"]:
        log(f"===== session {session['name']} (new agent, state loaded from disk) =====")
        agent = Agent(client, data_dir, mode, compact_threshold=compact_threshold)
        for turn in session["turns"]:
            log(f"--- {turn['id']}: {turn['text']}")
            rec = agent.ask(turn["text"], label=turn["id"])
            print(f"\n🤖 {rec['answer']}\n")
            turns.append({"session": session["name"], "id": turn["id"], "text": turn["text"], **rec})
    return turns


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--data", default=str(ROOT / "results" / "api_data"))
    ap.add_argument("--live", action="store_true", help="search the internet instead of the fixed snapshot")
    ap.add_argument("--compact-threshold", type=int, default=DEFAULT_THRESHOLD)
    args = ap.parse_args()

    scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
    data_dir = Path(args.data)
    measure.clean_state(data_dir, ROOT / "fixtures", live=args.live)
    mode = "live" if args.live else "snapshot"

    turns = run(scenario, make_client(), data_dir, mode, args.compact_threshold)

    results = measure.build_results(
        version="api", model=MODEL, effort=EFFORT, mode=mode, turns=turns,
        checks=measure.run_checks(scenario["checks"], data_dir, turns),
        loc={name: measure.count_loc(ROOT / "API" / "harness" / f"{name}.py") for name in HARNESS_FILES},
    )
    measure.write_results(results, Path(args.out))


if __name__ == "__main__":
    main()
