"""
caching.py - נקודות cache_control ("סימניות").

cache = השרת זוכר ~5 דקות "התחלה" של בקשה. אם הבקשה הבאה מתחילה *בדיוק* אותו דבר,
את החלק הזה משלמים ~10% (cache read). בפעם הראשונה ~125% (cache write).

שתי סימניות (מותר עד 4):
  1. על ה-system   -> שומר tools + system (הסדר בבקשה: tools -> system -> messages)
  2. על הבלוק האחרון בהודעה האחרונה -> שומר את כל השיחה עד עכשיו. זזה קדימה בכל קריאה.

הסימניות נוספות רק ל*עותק* של הבקשה, ברגע השליחה - לא להיסטוריה ולא לרשימה המקורית.
(הזזת cache_control לא נחשבת עריכת היסטוריה.)

CachingClient עוטף את ה-client האמיתי, כך ש-loop.py ו-compaction.py לא צריכים לדעת על זה.
"""
import copy

EPHEMERAL = {"type": "ephemeral"}   # ברירת מחדל: 5 דקות


def log(msg: str) -> None:
    print(f"[harness/caching.py] {msg}")


def add_breakpoints(request: dict) -> dict:
    """מחזיר עותק של הבקשה עם 2 סימניות. המקור לא משתנה."""
    req = dict(request)

    # סימנייה 1: system (מכסה גם את tools שלפניו)
    system = req.get("system")
    if isinstance(system, str):
        req["system"] = [{"type": "text", "text": system, "cache_control": EPHEMERAL}]

    # סימנייה 2: הבלוק האחרון של ההודעה האחרונה
    messages = copy.deepcopy(req.get("messages", []))
    if messages:
        last = messages[-1]
        if isinstance(last["content"], str):
            last["content"] = [{"type": "text", "text": last["content"]}]
        last["content"][-1]["cache_control"] = EPHEMERAL
    req["messages"] = messages
    return req


class _Messages:
    def __init__(self, inner):
        self._inner = inner

    def create(self, **kwargs):
        req = add_breakpoints(kwargs)
        log(f"2 breakpoints: system + last block of message #{len(req['messages'])}")
        return self._inner.create(**req)


class CachingClient:
    """עוטף client: client.messages.create(...) מוסיף סימניות ואז שולח."""
    def __init__(self, client):
        self.messages = _Messages(client.messages)
