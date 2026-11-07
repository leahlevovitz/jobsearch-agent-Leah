"""
tools.py - ה"תפריט" שהמודל רואה (סכמות JSON) + dispatch שמפעיל את הכלי הנכון.

הפונקציות עצמן נמצאות ב-shared/tools.py (משותפות ל-API ול-SDK).
כאן רק:
  schemas()  - רשימת הכלים בפורמט של ה-Messages API
  Dispatcher - מקבל (name, input), מפעיל, ומחזיר (text, is_error). אף פעם לא קורס.
"""
from shared.tools import JobTools, TOOL_NAMES, description, input_schema

MAX_RESULT_CHARS = 4000   # תקרה לפלט של כלי - הגנה על הטוקנים


def log(msg: str) -> None:
    print(f"[harness/tools.py] {msg}")


def schemas() -> list[dict]:
    """ה"תפריט" בפורמט של ה-Messages API.
    התיאור והסכמה מ-shared/tools.py - זהים ל-SDK.
    הסדר קבוע (TOOL_NAMES) - חשוב ל-cache: שינוי בסדר = cache חדש."""
    return [{"name": n, "description": description(n), "input_schema": input_schema(n)} for n in TOOL_NAMES]


# ---------- dispatch ----------

class Dispatcher:
    def __init__(self, job_tools: JobTools):
        self.tools = job_tools

    def __call__(self, name: str, tool_input: dict) -> tuple[str, bool]:
        """מפעיל כלי. מחזיר (טקסט, is_error). כל שגיאה הופכת להודעה למודל - לא לקריסה."""
        log(f"dispatch {name}({_short(tool_input)})")
        if name not in TOOL_NAMES:
            return f"Error: unknown tool '{name}'. available: {TOOL_NAMES}", True
        try:
            text = getattr(self.tools, name)(**tool_input)
        except TypeError as e:        # פרמטר חסר / מיותר
            return f"Error: bad arguments for {name}: {e}", True
        except (ValueError, KeyError) as e:   # קלט לא תקין (למשל job_id שלא קיים)
            return f"Error: {e}", True
        except Exception as e:        # כל השאר (אינטרנט וכו')
            return f"Error: {type(e).__name__}: {e}", True
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + "\n...(truncated)"
        return text, False


def _short(d: dict) -> str:
    s = ", ".join(f"{k}={v!r}" for k, v in d.items())
    return s if len(s) < 80 else s[:77] + "..."
