"""
measure.py - מדידה משותפת ל-API ול-SDK (כדי שההשוואה תהיה הוגנת):
  clean_state   - מצב נקי + העתקת "צילום" המשרות הקבוע
  run_checks    - בדיקות pass/fail (רובן על state.json, לא על טקסט)
  count_loc     - שורות קוד בקובץ;  count_replaces - שורות "# replaces: X" ב-SDK
  build_results / write_results - פורמט קובץ התוצאות

סוגי בדיקות ב-scenario.json:
  {"type": "state",  "path": "preferences.max_years", "eq": 1}            ערך ב-state.json
  {"type": "state",  "path": "preferences.areas", "contains": "מרכז קרוב"}  רשימה מכילה
  {"type": "state",  "path": "preferences.areas", "not_contains": "..."}
  {"type": "count",  "path": "saved_jobs", "where": "applied_at", "gte": 1}  כמה פריטים עם שדה לא ריק
  {"type": "count",  "path": "pref_history", "where": "key", "equals": "areas", "gte": 1}
  {"type": "tool",   "turn": "s1-t1", "tool": "search_jobs"}                 כלי הופעל בתור
  {"type": "answer", "turn": "s2-t1", "contains_any": ["jm-"]}               טקסט בתשובה
"""
import ast
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

FIELDS = ["input", "cache_write", "cache_read", "output"]


def log(msg: str) -> None:
    print(f"[shared/measure.py] {msg}")


# ======================= מצב נקי =======================

def clean_state(data_dir: Path, fixtures_dir: Path, live: bool) -> None:
    if data_dir.exists():
        shutil.rmtree(data_dir)
    data_dir.mkdir(parents=True)
    if not live:
        shutil.copytree(fixtures_dir / "snapshots", data_dir / "snapshots")
    log(f"clean state at {data_dir} ({'live' if live else 'snapshot from ' + str(fixtures_dir)})")


# ======================= בדיקות =======================

def _get(obj, path: str):
    for part in path.split("."):
        obj = obj[part]
    return obj


def _check(c: dict, state: dict, turns: dict) -> tuple[bool, str]:
    t = c["type"]
    if t == "state":
        v = _get(state, c["path"])
        if "eq" in c:
            return v == c["eq"], f"{c['path']} = {v!r}"
        if "contains" in c:
            return c["contains"] in v, f"{c['path']} = {v!r}"
        if "not_contains" in c:
            return c["not_contains"] not in v, f"{c['path']} = {v!r}"
    if t == "count":
        items = _get(state, c["path"])
        items = list(items.values()) if isinstance(items, dict) else items
        if "equals" in c:
            n = sum(1 for i in items if i.get(c["where"]) == c["equals"])
        else:
            n = sum(1 for i in items if i.get(c["where"]))
        return n >= c["gte"], f"{n} matching in {c['path']}"
    if t == "tool":
        called = turns[c["turn"]]["tools_called"]
        return c["tool"] in called, f"tools in {c['turn']}: {called}"
    if t == "answer":
        ans = turns[c["turn"]]["answer"]
        hit = [s for s in c["contains_any"] if s in ans]
        return bool(hit), f"found {hit}" if hit else "not found in answer"
    raise ValueError(f"bad check: {c}")


def run_checks(checks: list[dict], data_dir: Path, turns: list[dict]) -> list[dict]:
    state = json.loads((data_dir / "state.json").read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in turns}
    out = []
    for c in checks:
        try:
            ok, detail = _check(c, state, by_id)
        except (KeyError, TypeError) as e:
            ok, detail = False, f"error: {e!r}"
        out.append({"id": c["id"], "desc": c.get("desc", ""), "type": c["type"], "pass": ok, "detail": detail})
        log(f"{'PASS' if ok else 'FAIL'} {c['id']}: {detail}")
    return out


# ======================= שורות קוד =======================

def count_loc(path: Path) -> int:
    """שורות קוד: לא ריקות, לא הערה, לא ה-docstring של הקובץ."""
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    skip = set()
    if (doc := ast.get_docstring(tree, clean=False)) is not None:
        node = tree.body[0]
        skip = set(range(node.lineno, node.end_lineno + 1))
    return sum(1 for i, line in enumerate(src.splitlines(), 1)
               if i not in skip and line.strip() and not line.strip().startswith("#"))


def count_replaces(path: Path) -> dict[str, int]:
    """ב-SDK: כמה שורות מסומנות '# replaces: <name>' לכל חלק."""
    counts: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "# replaces:" in line:
            part = line.split("# replaces:")[1].split("(")[0]        # בלי ההסבר שבסוגריים
            for name in re.findall(r"[a-z_]+", part):
                counts[name] = counts.get(name, 0) + 1
    return counts


# ======================= קובץ תוצאות =======================

def build_results(version: str, model: str, effort: str, mode: str,
                  turns: list[dict], checks: list[dict], loc: dict) -> dict:
    tot = {f: sum(t[f] for t in turns) for f in FIELDS}
    total_in = tot["input"] + tot["cache_write"] + tot["cache_read"]
    tot.update({
        "model_calls": sum(t["model_calls"] for t in turns),
        "cost_usd": round(sum(t["cost_usd"] for t in turns), 5),
        "seconds": round(sum(t["seconds"] for t in turns), 2),
        "cache_pct": round(100 * tot["cache_read"] / total_in, 1) if total_in else 0.0,
        "checks_passed": f"{sum(c['pass'] for c in checks)}/{len(checks)}",
    })
    return {"version": version, "model": model, "effort": effort, "mode": mode,
            "run_at": datetime.now().isoformat(timespec="seconds"),
            "totals": tot, "turns": turns, "checks": checks, "loc": loc}


def write_results(results: dict, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    t = results["totals"]
    log(f"wrote {out}: ${t['cost_usd']}, {t['model_calls']} calls, cache {t['cache_pct']}%, checks {t['checks_passed']}")
