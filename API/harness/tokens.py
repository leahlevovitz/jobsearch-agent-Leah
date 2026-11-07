"""
tokens.py - שימוש ועלות לכל תור.

אחרי כל קריאה למודל resp.usage מכיל:
  input_tokens                 - קלט שלא מה-cache       (מחיר מלא)
  cache_creation_input_tokens  - קלט שנכתב ל-cache      (x1.25)
  cache_read_input_tokens      - קלט שנקרא מה-cache     (זול מאוד)
  output_tokens                - פלט, כולל thinking

TokenMeter:
  on_response(resp)   - מתחבר ל-loop.py ול-compaction.py, סופר כל קריאה
  start_turn / end_turn - מקבץ קריאות לתור אחד: טוקנים, קריאות, עלות, זמן
  context_tokens      - גודל הקונטקסט בקריאה האחרונה (בשביל compaction.py)
"""
import time

# דולר למיליון טוקנים (מהתיעוד, 2026-10). cache write = 5 דקות.
PRICES = {
    "claude-opus-5-5": {"input": 4.00, "cache_write": 5.00, "cache_read": 0.20, "output": 20.00},
}
FIELDS = ["input", "cache_write", "cache_read", "output"]


def log(msg: str) -> None:
    print(f"[harness/tokens.py] {msg}")


def usage_of(resp) -> dict:
    u = getattr(resp, "usage", None)
    get = (lambda k: (u.get(k) if isinstance(u, dict) else getattr(u, k, 0)) or 0) if u else (lambda k: 0)
    return {
        "input": get("input_tokens"),
        "cache_write": get("cache_creation_input_tokens"),
        "cache_read": get("cache_read_input_tokens"),
        "output": get("output_tokens"),
    }


def cost_of(tokens: dict, model: str) -> float:
    p = PRICES[model]
    return sum(tokens[f] * p[f] for f in FIELDS) / 1_000_000


def cache_pct(tokens: dict) -> float:
    """כמה אחוז מהקלט הגיע מה-cache."""
    total_in = tokens["input"] + tokens["cache_write"] + tokens["cache_read"]
    return round(100 * tokens["cache_read"] / total_in, 1) if total_in else 0.0


class TokenMeter:
    def __init__(self, model: str):
        if model not in PRICES:
            raise ValueError(f"no price for model {model}")
        self.model = model
        self.turns: list[dict] = []
        self.context_tokens = 0
        self._cur = None

    def start_turn(self, label: str) -> None:
        self._cur = {"turn": label, "model_calls": 0, **{f: 0 for f in FIELDS}, "_t0": time.perf_counter()}

    def on_response(self, resp) -> None:
        u = usage_of(resp)
        self.context_tokens = u["input"] + u["cache_write"] + u["cache_read"]
        if self._cur is not None:
            self._cur["model_calls"] += 1
            for f in FIELDS:
                self._cur[f] += u[f]
        log(f"call: in={u['input']} cache_w={u['cache_write']} cache_r={u['cache_read']} "
            f"out={u['output']} ${cost_of(u, self.model):.4f}")

    def end_turn(self, **extra) -> dict:
        t = self._cur
        t["seconds"] = round(time.perf_counter() - t.pop("_t0"), 2)
        t["cost_usd"] = round(cost_of(t, self.model), 5)
        t["cache_pct"] = cache_pct(t)
        t.update(extra)                          # למשל tools_called מ-loop.py
        self.turns.append(t)
        self._cur = None
        log(f"turn '{t['turn']}': {t['model_calls']} calls, ${t['cost_usd']:.4f}, "
            f"cache {t['cache_pct']}%, {t['seconds']}s")
        return t

    def totals(self) -> dict:
        tot = {f: sum(t[f] for t in self.turns) for f in FIELDS}
        tot["model_calls"] = sum(t["model_calls"] for t in self.turns)
        tot["cost_usd"] = round(cost_of(tot, self.model), 5)
        tot["cache_pct"] = cache_pct(tot)
        tot["seconds"] = round(sum(t["seconds"] for t in self.turns), 2)
        return tot
