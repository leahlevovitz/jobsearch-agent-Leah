"""
context.py - מה נכנס לכל תור, ובאיזה סדר.

סדר הבקשה:  tools -> system -> הודעות ישנות -> ההודעה החדשה
  tools, system      : קפואים. אותם בייטים בכל בקשה (בשביל ה-cache, ראו caching.py).
  הודעות ישנות       : רק מתווספות, אף פעם לא משתנות (append-only; גם חובה ב-Opus 5.5 בגלל thinking).
  ההודעה החדשה       : [תקציר זיכרון + תאריך]  +  [הטקסט של המשתמשת]

למה הזיכרון לא ב-system? כי הוא משתנה. שינוי ב-system = שבירת ה-cache של כל הבקשה.
מה *לא* נכנס: כל המשרות, כל ההיסטוריה של השינויים - המודל שולף בכלים (search_jobs, get_saved).
"""
from datetime import date

from shared.prompt import SYSTEM_PROMPT    # משותף ל-SDK - אותן הוראות בדיוק


def log(msg: str) -> None:
    print(f"[harness/context.py] {msg}")


def base_request(model: str, effort: str, max_tokens: int, tools: list[dict]) -> dict:
    """החלק הקבוע של כל בקשה. לא תלוי בשיחה, לא בתאריך, לא בזיכרון."""
    log(f"base request: model={model} effort={effort} tools={len(tools)} system={len(SYSTEM_PROMPT)} chars")
    return {
        "model": model,
        "max_tokens": max_tokens,
        "output_config": {"effort": effort},
        "system": SYSTEM_PROMPT,
        "tools": tools,
    }


def user_turn(text: str, memory_brief: str, today: date | None = None) -> dict:
    """ההודעה החדשה: בלוק זיכרון (משתנה) + מה שהמשתמשת כתבה."""
    today = today or date.today()
    memory_block = f"<memory date=\"{today.isoformat()}\">\n{memory_brief}\n</memory>"
    log(f"user turn: memory {len(memory_block)} chars + text {len(text)} chars")
    return {
        "role": "user",
        "content": [
            {"type": "text", "text": memory_block},
            {"type": "text", "text": text},
        ],
    }
