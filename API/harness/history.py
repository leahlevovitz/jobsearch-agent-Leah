"""
history.py - השיחה נשמרת לדיסק. append-only: רק מוסיפים שורות, אף פעם לא מוחקים או משנים.

קובץ לכל סשן: data/sessions/<session_id>.jsonl  (שורה = JSON אחד)
  {"at": ..., "type": "message",    "message": {...}}           <- הודעה בשיחה
  {"at": ..., "type": "compaction", "summary": "...", "upto": N} <- סיכום (compaction.py) של N ההודעות הראשונות

load() בונה מחדש את מה שהמודל צריך לראות:
  אם אין סיכום - כל ההודעות.
  אם יש - הודעת סיכום + רק ההודעות שאחרי הסיכום האחרון.
"""
import json
from datetime import datetime
from pathlib import Path


def log(msg: str) -> None:
    print(f"[harness/history.py] {msg}")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class History:
    def __init__(self, data_dir: Path, session_id: str | None = None):
        self.dir = Path(data_dir) / "sessions"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.session_id = session_id or datetime.now().strftime("s%Y%m%d-%H%M%S-%f")
        self.path = self.dir / f"{self.session_id}.jsonl"
        log(f"session {self.session_id} ({'resume' if self.path.exists() else 'new'})")

    # ---------- כתיבה (רק הוספה) ----------

    def _append(self, record: dict) -> None:
        with self.path.open("a", encoding="utf-8") as f:       # "a" = append, לא דורס
            f.write(json.dumps({"at": _now(), **record}, ensure_ascii=False) + "\n")

    def append_message(self, message: dict) -> None:
        self._append({"type": "message", "message": message})

    def append_compaction(self, summary: str, upto: int) -> None:
        """upto = כמה הודעות (מתחילת הסשן) הסיכום מחליף."""
        self._append({"type": "compaction", "summary": summary, "upto": upto})
        log(f"compaction recorded (replaces first {upto} messages)")

    # ---------- קריאה ----------

    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def all_messages(self) -> list[dict]:
        """כל ההודעות אי פעם, בלי סיכומים - לתיעוד."""
        return [r["message"] for r in self.records() if r["type"] == "message"]

    def load(self) -> list[dict]:
        """מה שהמודל צריך לראות: סיכום אחרון (אם יש) + ההודעות שאחריו."""
        msgs = self.all_messages()
        compactions = [r for r in self.records() if r["type"] == "compaction"]
        if not compactions:
            log(f"loaded {len(msgs)} messages")
            return msgs
        last = compactions[-1]
        rest = msgs[last["upto"]:]
        summary_msg = {"role": "user", "content": f"[Summary of the earlier conversation]\n{last['summary']}"}
        log(f"loaded summary + {len(rest)} messages (of {len(msgs)} total)")
        return [summary_msg, *rest]

    @classmethod
    def latest_session_id(cls, data_dir: Path) -> str | None:
        """המזהה של הסשן האחרון ששמור - כדי להמשיך ממנו (resume)."""
        files = sorted((Path(data_dir) / "sessions").glob("*.jsonl"))
        return files[-1].stem if files else None
