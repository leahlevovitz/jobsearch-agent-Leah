"""
compaction.py - כשהשיחה ארוכה מעבר לסף, מסכמים את כל השיחה וממשיכים מהסיכום.

צורה: "simple compaction" (ההמלצה בתיעוד של Opus 5.5):
  * מחליפים את *כל* ההיסטוריה בסיכום אחד. לא משאירים "זנב" של הודעות ישנות,
    כי בלוקי thinking ישנים שנשלחים אחרי סיכום נפסלים (שגיאה 400).
  * רק בין תורות - אף פעם לא באמצע סבב כלים (tool_use שמחכה ל-tool_result).
  * history.py לא מוחק כלום: מוסיף שורת compaction, ו-load() מתחיל ממנה.

העדפות ומשרות שמורות לא תלויות בסיכום - הן ב-state.json ונכנסות בכל תור (memory.py).
"""
import re
from typing import Callable

from harness.history import History

DEFAULT_THRESHOLD = 30_000   # טוקנים בקונטקסט של הקריאה האחרונה

# הנחיית הסיכום המומלצת בתיעוד. המשפט האחרון חשוב: הבקשה עדיין כוללת tools.
SUMMARY_PROMPT = (
    "Summarize the transcript inside <summary></summary> tags. Include relevant information in the summary "
    "such that this conversation will be continued by a new context window without needing to redo work or be "
    "reprovided with relevant constraints or context. Be sure to preserve: (1) any difficulties or problems that "
    "came up, and how they were handled or resolved; (2) any possibilities, options, or approaches that were "
    "raised, tried, or set aside, and why; (3) anything that was asked for, decided, agreed, ruled out, or "
    "established as a preference, constraint, or boundary - stated exactly; (4) exactly where things stand now - "
    "what has been covered, settled, or completed so far; (5) anything still open, unresolved, promised, or "
    "expected to happen next; (6) specific details that would be hard to reconstruct - names, numbers, dates, "
    "exact wording, links or references - kept exactly. Be complete on these even at the cost of length; keep "
    "everything else concise. Weight the two voices differently: keep what the user said, asked for, shared, or "
    "established carefully and close to their own words; your own explanations and reasoning can be condensed "
    "much further, to what they concluded or produced - as long as nothing in the six items above is dropped. "
    "Do not call any tools while writing this summary; respond with text only."
)


def log(msg: str) -> None:
    print(f"[harness/compaction.py] {msg}")


class Compactor:
    def __init__(self, client, request: dict, history: History,
                 threshold: int = DEFAULT_THRESHOLD, on_response: Callable = lambda r: None):
        self.client = client
        self.request = request          # אותה בקשה בדיוק (system+tools) -> גם הסיכום נהנה מה-cache
        self.history = history
        self.threshold = threshold
        self.on_response = on_response  # כדי ש-tokens.py יספור גם את קריאת הסיכום
        self.count = 0

    def maybe_compact(self, messages: list[dict], context_tokens: int) -> list[dict]:
        """נקרא לפני תור חדש. מחזיר את ה-messages להמשך (אותה רשימה, או [סיכום])."""
        if context_tokens < self.threshold or not messages:
            log(f"context {context_tokens} < threshold {self.threshold} - no compaction")
            return messages
        if _waiting_for_tool_result(messages):
            log("in the middle of a tool round - not compacting now")
            return messages

        log(f"context {context_tokens} >= threshold {self.threshold} - summarizing {len(messages)} messages")
        ask = {"role": "user", "content": SUMMARY_PROMPT}
        resp = self.client.messages.create(**self.request, messages=[*messages, ask])
        self.on_response(resp)
        text = "".join(getattr(b, "text", "") if not isinstance(b, dict) else b.get("text", "")
                       for b in resp.content)
        m = re.search(r"<summary>(.*?)</summary>", text, re.S)
        summary = (m.group(1) if m else text).strip()

        self.history.append_compaction(summary, upto=len(self.history.all_messages()))
        self.count += 1
        new_messages = self.history.load()
        log(f"compacted: {len(messages)} messages -> {len(new_messages)} (summary {len(summary)} chars)")
        return new_messages


def _waiting_for_tool_result(messages: list[dict]) -> bool:
    """האם ההודעה האחרונה היא של המודל ויש בה tool_use (כלומר מחכה לתוצאה)."""
    last = messages[-1]
    if last["role"] != "assistant" or isinstance(last["content"], str):
        return False
    return any(b.get("type") == "tool_use" for b in last["content"])
