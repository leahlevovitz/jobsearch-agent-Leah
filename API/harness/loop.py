"""
loop.py - לולאת הסוכן.

הלולאה רצה כל עוד stop_reason == "tool_use":
  1. שולחים למודל את השיחה
  2. אם ביקש כלים - מריצים את כולם ומחזירים את כל ה-tool_result בהודעה אחת
  3. חוזרים ל-1
אחרת - מחזירים את התשובה הסופית.

הקובץ לא יודע כלום על משרות. מה שהוא צריך מגיע מבחוץ:
  client     - מי ששולח למודל (אמיתי, או מדומה בבדיקות)
  request    - הפרמטרים הקבועים (model, system, tools...) - נבנים ב-context.py / caching.py
  dispatch   - פונקציה שמריצה כלי: (name, input) -> (text, is_error) - מ-tools.py
  on_response- נקרא אחרי כל קריאה למודל (למשל tokens.py סופר טוקנים)
  on_message - נקרא על כל הודעה חדשה שנוספת לשיחה (למשל history.py שומר לדיסק)
"""
from dataclasses import dataclass, field
from typing import Callable

MAX_STEPS = 10   # הגנה מלולאה אינסופית: לכל היותר 10 קריאות למודל בתור אחד


def log(msg: str) -> None:
    print(f"[harness/loop.py] {msg}")


@dataclass
class TurnResult:
    text: str                                   # התשובה הסופית למשתמשת
    stop_reason: str
    model_calls: int = 0                        # כמה פעמים פנינו למודל בתור הזה
    tools_called: list[str] = field(default_factory=list)


def _as_dict(block) -> dict:
    """בלוק מה-SDK (אובייקט) -> dict רגיל. ככה אפשר לשמור לדיסק ולהחזיר בדיוק כמו שהוא.
    exclude_none: שדות ריקים לא נשלחים חזרה."""
    if isinstance(block, dict):
        return block
    return block.model_dump(mode="json", exclude_none=True)


def run_turn(client, request: dict, messages: list[dict],
             dispatch: Callable[[str, dict], tuple[str, bool]],
             on_response: Callable = lambda resp: None,
             on_message: Callable = lambda msg: None) -> TurnResult:
    """מריץ תור אחד: מהודעת המשתמשת (כבר בתוך messages) ועד תשובה סופית."""
    result = TurnResult(text="", stop_reason="")

    while result.model_calls < MAX_STEPS:
        result.model_calls += 1
        log(f"call #{result.model_calls} -> model ({len(messages)} messages)")
        resp = client.messages.create(**request, messages=messages)
        on_response(resp)

        # מוסיפים את *כל* התוכן (כולל thinking) - חובה להחזיר אותו בדיוק כמו שהוא
        content = [_as_dict(b) for b in resp.content]
        assistant_msg = {"role": "assistant", "content": content}
        messages.append(assistant_msg)
        on_message(assistant_msg)
        result.stop_reason = resp.stop_reason
        log(f"stop_reason={resp.stop_reason}")

        if resp.stop_reason != "tool_use":
            break

        # מריצים את כל הכלים שהמודל ביקש, ואוספים את כל התוצאות
        tool_results = []
        for block in content:
            if block["type"] != "tool_use":
                continue
            result.tools_called.append(block["name"])
            text, is_error = dispatch(block["name"], block["input"])
            log(f"tool {block['name']} -> {'ERROR' if is_error else 'ok'} ({len(text)} chars)")
            tool_result = {"type": "tool_result", "tool_use_id": block["id"], "content": text}
            if is_error:
                tool_result["is_error"] = True
            tool_results.append(tool_result)

        # כל ה-tool_result חוזרים בהודעה אחת
        user_msg = {"role": "user", "content": tool_results}
        messages.append(user_msg)
        on_message(user_msg)
    else:
        log(f"stopped after MAX_STEPS={MAX_STEPS}")
        result.stop_reason = "max_steps"

    result.text = "\n".join(b["text"] for b in content if b["type"] == "text").strip()
    if result.stop_reason == "refusal":
        result.text = result.text or "(המודל סירב לבקשה)"
    return result
