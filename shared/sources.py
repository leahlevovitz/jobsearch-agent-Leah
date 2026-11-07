"""
sources.py - מאיפה מגיעות המשרות.
כל מקור הוא פונקציה: fetch_xxx(mode, data_dir) -> SourceResult
כדי להוסיף אתר חדש: כותבים פונקציה אחת ומוסיפים שורה ל-SOURCES.

mode:
  "live"     - מביאים מהאינטרנט עכשיו. שומרים עותק. אם נכשל - משתמשים בעותק ומסמנים stale.
  "snapshot" - רק מהעותק השמור (לבדיקות ולתרחיש - כדי שכל ריצה תקבל אותן משרות).

אתרים שנבדקו ולא נכללו (נובמבר 2026):
  gov.il / שירות המדינה - חוסם תוכנות (403).
  JobMaster - כמעט אין בו משרות הייטק; החיפוש שלו לא מדויק.
  Indeed - החיפוש עובד, אבל דף המשרה חסום (403) -> רק תקציר. מועמד להוספה בהמשך.
"""
import html
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from shared.jobs import Job, job_experience, is_student, is_hybrid, needs_masters

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
POLITE_DELAY = 1.0   # שנייה בין בקשות לאותו אתר - לא להעמיס


@dataclass
class SourceResult:
    name: str
    jobs: list[Job] = field(default_factory=list)
    fetched_at: str | None = None   # מתי המידע נאסף באמת
    stale: bool = False             # True = האינטרנט נכשל, זה מידע ישן
    error: str | None = None


def _http_get(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "he"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _clean(fragment: str) -> str:
    """HTML -> טקסט רגיל בשורה אחת."""
    text = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="minutes")


def _live_or_snapshot(name: str, url: str, mode: str, data_dir: Path) -> tuple[str | None, SourceResult]:
    """הלוגיקה המשותפת: מנסים אינטרנט, נופלים לעותק השמור. מחזיר (html, תוצאה-חלקית)."""
    snap = data_dir / "snapshots" / f"{name}.html"
    result = SourceResult(name)
    if mode == "live":
        try:
            page = _http_get(url)
            snap.parent.mkdir(parents=True, exist_ok=True)
            snap.write_text(page, encoding="utf-8")
            result.fetched_at = datetime.now().isoformat(timespec="minutes")
            return page, result
        except Exception as e:                  # אינטרנט נפל / האתר חסם
            result.error = f"{type(e).__name__}: {e}"[:200]
            result.stale = True
    if snap.exists():
        result.fetched_at = _mtime(snap)
        return snap.read_text(encoding="utf-8"), result
    result.error = result.error or "no snapshot"
    return None, result


# ======================= AllJobs =======================
# כמה חיפושים לפי התחומים, מאוחדים בלי כפילויות. הסינון לפי אזור/תחום/ניסיון - אצלנו (jobs.filter_jobs).
# יתרון גדול: התיאור המלא (כולל דרישות) נמצא כבר בדף התוצאות - אין צורך להיכנס לכל משרה.

_AJ = "https://www.alljobs.co.il/SearchResultsGuest.aspx?page=1&position=&type=&city=&region=&freetxt="
ALLJOBS_SEARCHES = {
    "dev":        "מפתח תוכנה",
    "developer":  "developer",
    "junior":     "junior",
    "junior_he":  "ג'וניור",
    "data":       "data",
    "ai":         "AI",
    "automation": "אוטומציה",
}

_AJ_TITLE = re.compile(r'href="/Search/UploadSingle\.aspx\?JobID=(\d+)"[^>]*>\s*<h2[^>]*>(.*?)</h2>', re.S)
_AJ_EMPLOYER = re.compile(r'<div class="T14">\s*<a[^>]*>(.*?)</a>', re.S)
# שני עיצובים: עברית (RTL) ואנגלית (-ltr / LTR)
_AJ_LOCATION = re.compile(r'job-content-top-location(?:-ltr)?">(.*?)</div>', re.S)
_AJ_DESC = re.compile(r'job-content-top-desc[^"]*(?:RTL|LTR)"\s*>', re.S)
_AJ_DESC_END = ("לעוד משרות", 'class="job-content-top-desc"', "job-content-top-moreimg")
_MANY_PLACES = re.compile(r"מספר מקומות|(?i:multiple|several) locations")


def parse_alljobs(page: str) -> list[Job]:
    jobs = []
    matches = list(_AJ_TITLE.finditer(page))
    for i, m in enumerate(matches):
        # הגוף של משרה = מהכותרת שלה ועד הכותרת של הבאה
        body = page[m.end(): matches[i + 1].start() if i + 1 < len(matches) else len(page)]
        title = _clean(m.group(2))
        employer = _clean(e.group(1)) if (e := _AJ_EMPLOYER.search(body)) else ""
        location = ""
        if loc := _AJ_LOCATION.search(body):
            location = re.sub(r"מיקום המשרה:|Location:", "", _clean(loc.group(1))).strip()
        if _MANY_PLACES.search(location):
            location = ""                                    # לא ידוע -> נשאר (כמו ניסיון לא ידוע)
        desc = ""
        if d := _AJ_DESC.search(body):                        # רק התיאור - לא תפריטים ופרסומות
            ends = [e for m_ in _AJ_DESC_END if (e := body.find(m_, d.end())) > 0]
            desc = _clean(body[d.end(): min(ends) if ends else d.end() + 6000])
        text = f"{title} {desc}"
        jobs.append(Job(
            job_id=f"aj-{m.group(1)}",
            source="alljobs",
            title=title[:80],
            employer=employer[:40],
            location=location[:60],
            experience=job_experience(title, desc),
            student=is_student(text),
            hybrid=is_hybrid(text),
            masters=needs_masters(desc),
            summary=desc[:500],
            url=f"https://www.alljobs.co.il/Search/UploadSingle.aspx?JobID={m.group(1)}",
        ))
    return jobs


def fetch_alljobs(mode: str, data_dir: Path) -> SourceResult:
    result = SourceResult("alljobs")
    by_id: dict[str, Job] = {}
    times, errors = [], []
    for name, query in ALLJOBS_SEARCHES.items():
        page, part = _live_or_snapshot(f"alljobs_{name}", _AJ + urllib.parse.quote(query), mode, data_dir)
        result.stale = result.stale or part.stale
        if part.fetched_at:
            times.append(part.fetched_at)
        if part.error:
            errors.append(f"{name}: {part.error}")
        for job in parse_alljobs(page) if page else []:
            by_id.setdefault(job.job_id, job)       # אותה משרה משני חיפושים -> פעם אחת
        if mode == "live":
            time.sleep(POLITE_DELAY)
    result.jobs = list(by_id.values())
    result.fetched_at = min(times) if times else None   # הישן מביניהם - כדי לא להטעות
    result.error = "; ".join(errors)[:300] or None
    return result


# ======================= כל המקורות =======================

SOURCES = {
    "alljobs": fetch_alljobs,
    # "indeed": fetch_indeed,   <- אתר חדש = פונקציה + שורה כאן
}


def fetch_all(mode: str, data_dir: Path) -> list[SourceResult]:
    """מריץ את כל המקורות. מקור שנכשל לא מפיל את האחרים."""
    results = []
    for name, fn in SOURCES.items():
        try:
            results.append(fn(mode, data_dir))
        except Exception as e:
            results.append(SourceResult(name, error=f"{type(e).__name__}: {e}"[:200], stale=True))
    return results
