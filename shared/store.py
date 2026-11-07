"""
store.py - המצב של הסוכן על הדיסק (data/state.json).
זה ה"זיכרון" שנשאר בין סשנים. אין כאן AI - רק קריאה וכתיבה.

מבנה הקובץ:
{
  "preferences": {"areas": [...], "max_years": 2, "fields": ["פיתוח", "Data", ...], "exclude": [...]},
  "pref_history": [{"at", "key", "old", "new"}],      <- כל שינוי בהעדפה (לבקשות סותרות)
  "saved_jobs":   {"aj-123": {...משרה..., "note", "deadline", "saved_at", "applied_at"}},
  "seen_ids":     ["jm-123", "jm-456"]                  <- משרות שכבר הוצגו (לסימון NEW)
}
"""
import json
import os
from datetime import datetime
from pathlib import Path

from shared.jobs import DEFAULT_AREAS, DEFAULT_FIELDS, DEFAULT_MAX_YEARS, Job

ALLOWED_PREFS = {"areas", "max_years", "exclude", "fields", "no_masters"}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _empty_state() -> dict:
    return {
        "preferences": {"areas": list(DEFAULT_AREAS), "max_years": DEFAULT_MAX_YEARS,
                        "fields": list(DEFAULT_FIELDS), "no_masters": False, "exclude": []},
        "pref_history": [],
        "saved_jobs": {},
        "seen_ids": [],
    }


class Store:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "state.json"
        self.state = self._load()

    # ---------- קריאה / כתיבה ----------

    def _load(self) -> dict:
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return _empty_state()

    def save(self) -> None:
        """כתיבה בטוחה: קודם לקובץ זמני, ואז החלפה. אם התוכנה קורסת באמצע - הקובץ הישן לא נהרס."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---------- העדפות ----------

    @property
    def prefs(self) -> dict:
        return self.state["preferences"]

    def set_pref(self, key: str, value) -> dict:
        """משנה העדפה ושומר את הערך הקודם בהיסטוריה. מחזיר {old, new} כדי שהמודל יראה מה השתנה."""
        if key not in ALLOWED_PREFS:
            raise ValueError(f"unknown preference '{key}'. allowed: {sorted(ALLOWED_PREFS)}")
        old = self.prefs.get(key)
        self.prefs[key] = value
        self.state["pref_history"].append({"at": _now(), "key": key, "old": old, "new": value})
        self.save()
        return {"key": key, "old": old, "new": value}

    # ---------- משרות שמורות ----------

    def save_job(self, job: Job, note: str = "", deadline: str | None = None) -> bool:
        """מחזיר False אם המשרה כבר שמורה (לא שומרים פעמיים). deadline = "YYYY-MM-DD" או None."""
        if job.job_id in self.state["saved_jobs"]:
            return False
        self.state["saved_jobs"][job.job_id] = {**job.to_dict(), "note": note, "deadline": deadline,
                                                "saved_at": _now(), "applied_at": None}
        self.save()
        return True

    def saved_jobs(self) -> list[dict]:
        return list(self.state["saved_jobs"].values())

    def mark_applied(self, job_id: str) -> dict:
        """ה'כפתור' של 'הגשתי'. עובד רק על משרה שמורה."""
        if job_id not in self.state["saved_jobs"]:
            raise KeyError(f"'{job_id}' is not a saved job. save_job it first")
        self.state["saved_jobs"][job_id]["applied_at"] = _now()
        self.save()
        return {"job_id": job_id, "applied": True}

    def applied_ids(self) -> set[str]:
        return {k for k, v in self.state["saved_jobs"].items() if v.get("applied_at")}

    # ---------- משרות שכבר נראו ----------

    def mark_seen(self, jobs: list[Job]) -> list[Job]:
        """מסמן משרות כ'נראו'. מחזיר רק את אלה שהן חדשות (לא נראו קודם)."""
        seen = set(self.state["seen_ids"])
        new = [j for j in jobs if j.job_id not in seen]
        self.state["seen_ids"].extend(j.job_id for j in new)
        self.save()
        return new
