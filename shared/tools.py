"""
tools.py - הפעולות שהסוכן יכול לבצע. Python רגיל, בלי AI ובלי סכמות.
API/harness/tools.py ו-SDK/tools.py עוטפים את הפונקציות האלה כל אחד בדרך שלו.

עקרונות:
  * כל כלי מחזיר מחרוזת קצרה (חוסך טוקנים).
  * קלט לא תקין -> ValueError/KeyError עם הסבר. ה-harness הופך את זה ל-is_error.
  * ה-docstring של כל מתודה הוא התיאור שהמודל רואה - זהה בשתי הגרסאות.
"""
from datetime import date
from pathlib import Path

from shared.jobs import FIELDS, Job, filter_jobs
from shared.sources import fetch_all
from shared.store import Store

MAX_LINES = 8   # כמה משרות לכל היותר בתשובה אחת (חוסך טוקנים)


class JobTools:
    def __init__(self, data_dir: Path, mode: str = "live"):
        if mode not in ("live", "snapshot"):
            raise ValueError("mode must be 'live' or 'snapshot'")
        self.data_dir = Path(data_dir)
        self.mode = mode
        self.store = Store(self.data_dir)
        self._last: dict[str, Job] = {}   # תוצאות החיפוש האחרון, לפי job_id

    # ======================= כלים =======================

    def search_jobs(self, keyword: str = "", limit: int = MAX_LINES) -> str:
        """Search live job sites for entry-level tech jobs (user's fields, up to max_years experience) in the user's areas.
Filters by saved preferences and hides jobs already applied to.
Ranks: no experience > up to 1 year / student > up to 2 years > unknown ("?").
Returns one compact line per job: id | title | employer | location | experience | link.
NEW = not shown in an earlier search."""
        results = fetch_all(self.mode, self.data_dir)
        jobs = [j for r in results for j in r.jobs]
        self._last = {j.job_id: j for j in jobs}

        p = self.store.prefs
        jobs = filter_jobs(jobs, p["areas"], p["max_years"], p.get("fields"))
        jobs = [j for j in jobs if not any(w in f"{j.title} {j.employer}" for w in p["exclude"])]
        if p.get("no_masters"):
            jobs = [j for j in jobs if not j.masters]
        applied = self.store.applied_ids()
        jobs = [j for j in jobs if j.job_id not in applied]
        if keyword:
            jobs = [j for j in jobs if keyword in f"{j.title} {j.employer}"]
        new_ids = {j.job_id for j in self.store.mark_seen(jobs)}

        lines = [_source_status(r) for r in results]
        lines.append(f"{len(jobs)} matching, {len(new_ids)} new")
        for j in jobs[:max(1, int(limit))]:
            tag = "NEW " if j.job_id in new_ids else ""
            lines.append(f"{tag}{j.compact()}")
        if len(jobs) > limit:
            lines.append(f"(+{len(jobs) - limit} more, ask with a keyword)")
        return "\n".join(lines)

    def save_job(self, job_id: str, note: str = "", deadline: str = "") -> str:
        """Save a job the user is interested in. Use the exact id from search_jobs.
Optional: a short note, and deadline = date to apply by, as YYYY-MM-DD (compute it from today's date in <memory>)."""
        if deadline:
            try:
                date.fromisoformat(deadline)
            except ValueError:
                raise ValueError(f"deadline must be YYYY-MM-DD, got '{deadline}'")
        job = self._find(job_id)
        if not self.store.save_job(job, note, deadline or None):
            return f"already saved: {job_id}"
        return f"saved{' (apply by ' + deadline + ')' if deadline else ''}: {job.compact()}"

    def mark_applied(self, job_id: str) -> str:
        """Mark a saved job as applied ("הגשתי"). Applied jobs no longer appear in search_jobs."""
        self.store.mark_applied(job_id)
        return f"applied: {job_id}"

    def set_preference(self, key: str, value) -> str:
        """Change a saved preference. Returns old and new value.
key 'areas': list of region names ("ירושלים והסביבה", "קרוב לירושלים", "מרכז קרוב") and/or city names.
key 'max_years': number. Translate the user's words: "ללא ניסיון"=0, "קצת ניסיון"/"עד שנה"=1, "עד שנתיים"=2.
key 'fields': list from ["פיתוח", "Data", "AI", "אוטומציה"].
key 'no_masters': true = hide jobs that require a master's degree.
key 'exclude': list of words to hide, e.g. ["Embedded"]."""
        value = _validate_pref(key, value)
        change = self.store.set_pref(key, value)
        return f"preference {key}: {change['old']} -> {change['new']}"

    def get_saved(self, job_id: str = "") -> str:
        """Without job_id: current preferences and all saved jobs (open / APPLIED, deadline).
With job_id: full details of one saved job, including a summary of its description and requirements
(use this before writing a cover letter)."""
        if job_id:
            s = self.store.state["saved_jobs"].get(job_id)
            if not s:
                raise KeyError(f"'{job_id}' is not a saved job")
            return (f"{s['job_id']} | {s['title']} | {s['employer']} | {s['location']} | {s['url']}\n"
                    f"deadline: {s.get('deadline')} | note: {s['note']}\nsummary: {s.get('summary', '')}")
        p = self.store.prefs
        lines = [f"prefs: areas={p['areas']} max_years={p['max_years']} fields={p.get('fields')} "
                 f"no_masters={p.get('no_masters')} exclude={p['exclude']}"]
        for s in self.store.saved_jobs():
            status = "APPLIED" if s.get("applied_at") else "open"
            lines.append(f"{status} {s['job_id']} | {s['title']} | {s['location']} | deadline {s.get('deadline')} "
                         f"| {s['url']} | note: {s['note']}")
        if len(lines) == 1:
            lines.append("no saved jobs")
        return "\n".join(lines)

    # ======================= עזר =======================

    def _find(self, job_id: str) -> Job:
        """מחפש משרה בחיפוש האחרון. בסשן חדש - בעותק השמור (בלי אינטרנט)."""
        if job_id not in self._last:
            for r in fetch_all("snapshot", self.data_dir):
                self._last.update({j.job_id: j for j in r.jobs})
        if job_id not in self._last:
            raise KeyError(f"unknown job_id '{job_id}'. run search_jobs and use an id from its output")
        return self._last[job_id]


TOOL_NAMES = ["search_jobs", "save_job", "mark_applied", "set_preference", "get_saved"]

# מה כל כלי מקבל (JSON Schema). משותף ל-API ול-SDK כדי שהמודל יראה בדיוק אותו דבר.
TOOL_INPUTS = {
    "search_jobs": {
        "keyword": {"type": "string", "description": "optional word to filter titles, e.g. 'Python'"},
        "limit": {"type": "integer", "description": "max lines to return (default 8)"},
    },
    "save_job": {
        "job_id": {"type": "string", "description": "exact id from search_jobs, e.g. 'aj-8743346'"},
        "note": {"type": "string", "description": "short note, optional"},
        "deadline": {"type": "string", "description": "apply-by date YYYY-MM-DD, optional"},
    },
    "mark_applied": {
        "job_id": {"type": "string", "description": "id of a saved job"},
    },
    "set_preference": {
        "key": {"type": "string", "enum": ["areas", "max_years", "fields", "no_masters", "exclude"]},
        "value": {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "number"}, {"type": "boolean"}],
                  "description": "areas/fields/exclude: list of strings. max_years: number. no_masters: boolean"},
    },
    "get_saved": {
        "job_id": {"type": "string", "description": "optional: one saved job id for full details"},
    },
}
TOOL_REQUIRED = {"save_job": ["job_id"], "mark_applied": ["job_id"], "set_preference": ["key", "value"]}


def input_schema(name: str) -> dict:
    return {"type": "object", "properties": TOOL_INPUTS[name], "required": TOOL_REQUIRED.get(name, [])}


def description(name: str) -> str:
    """התיאור שהמודל רואה = ה-docstring של המתודה."""
    import inspect
    return inspect.getdoc(getattr(JobTools, name))


def _source_status(r) -> str:
    if r.error and not r.jobs:
        return f"source {r.name}: FAILED ({r.error})"
    state = "STALE (live failed, old copy)" if r.stale else "ok"
    return f"source {r.name}: {state}, fetched {r.fetched_at}, {len(r.jobs)} raw"


def _validate_pref(key: str, value):
    if key == "no_masters":
        if isinstance(value, str) and value.lower() in ("true", "false"):
            value = value.lower() == "true"
        if not isinstance(value, bool):
            raise ValueError("no_masters must be true or false")
        return value
    if key == "max_years":
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError("max_years must be a number, e.g. 2")
        if not 0 <= value <= 10:
            raise ValueError("max_years must be between 0 and 10")
        return value
    if key in ("areas", "exclude", "fields"):
        if isinstance(value, str):
            value = [v.strip() for v in value.split(",") if v.strip()]
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"{key} must be a list of strings")
        if key in ("areas", "fields") and not value:
            raise ValueError(f"{key} cannot be empty")
        if key == "fields" and (bad := [v for v in value if v not in FIELDS]):
            raise ValueError(f"unknown fields {bad}. allowed: {list(FIELDS)}")
        return value
    raise ValueError(f"unknown preference '{key}'. allowed: areas, max_years, fields, no_masters, exclude")
