"""
jobs.py - מה זו "משרה" ואיך מסננים משרות.
אין כאן AI ואין אינטרנט. רק נתונים וחוקים.
"""
import re
from dataclasses import dataclass, asdict

# אזורים עם שם. בהעדפות אפשר לשים שם אזור ("מרכז") או עיר בודדת ("מודיעין").
# שלוש "טבעות" לפי מרחק מירושלים. המרכז הרחוק (הרצליה, רעננה, כפר סבא...) לא נכלל בכוונה.
REGIONS = {   # עברית + אנגלית (יש מודעות באנגלית)
    "ירושלים והסביבה": ["ירושלים", "מבשרת", "מעלה אדומים", "גבעת זאב", "בית שמש",
                         "אבו גוש", "צור הדסה", "קריית יערים",
                         "Jerusalem", "Mevaseret", "Maale Adumim", "Beit Shemesh"],   # עד ~30 דק'
    "קרוב לירושלים": ["מודיעין", "שוהם", "לוד", "רמלה", "אלעד",
                       "Modiin", "Modi'in", "Shoham", "Lod", "Ramla", "Elad"],          # ~30-45 דק'
    "מרכז קרוב": ["ראשון לציון", "רחובות", "נס ציונה", "אור יהודה", "יהוד", "רמת גן",
                  "גבעתיים", "פתח תקווה", "בני ברק", "תל אביב",
                  "Rishon", "Rehovot", "Ness Ziona", "Nes Ziona", "Or Yehuda", "Yehud", "Ramat Gan",
                  "Givatayim", "Petah Tikva", "Petach Tikva", "Bnei Brak", "Tel Aviv"],  # ~45-75 דק'
}
DEFAULT_AREAS = ["ירושלים והסביבה", "קרוב לירושלים", "מרכז קרוב"]
DEFAULT_MAX_YEARS = 2  # "עד שנתיים ניסיון"

# תחומים: משרה עוברת אם ב*כותרת* שלה יש אחת המילים של תחום מועדף.
# אותיות גדולות (AI, ML, QA, BI) - רגישות לאותיות, כדי ש-"maintain" לא ייתפס כ-AI.
FIELDS = {
    "פיתוח": [r"מפתח\s*[/.]?\s*ת?\s*(?:תוכנה|full|back|front|web|אפליקציות)", r"פיתוח תוכנה", r"מתכנת",
              r"(?i:developer|programmer|full\s*stack|back\s*-?end|front\s*-?end|software)"],
    "Data": [r"(?i:\bdata\b|analyst)", r"דאטה", r"\bBI\b", r"אנליסט", r"נתונים", r"(?i:\bsql\b)"],
    "AI": [r"\bAI\b", r"\bML\b", r"\bLLM", r"בינה מלאכותית", r"(?i:machine learning|computer vision|genai)"],
    "אוטומציה": [r"אוטומציה", r"(?i:automation)", r"\bQA\b", r"\bRPA\b", r"בודק\s*[/.]?\s*ת?\s*תוכנה"],
}
DEFAULT_FIELDS = list(FIELDS)
# כותרות שנראות כמו "מפתח" אבל הן לא תכנות
_NOT_TECH = re.compile(r"למידה|הדרכה|עסקי|מכירות|מכני|מרכיב|חשמלאי|(?i:recruit|sales|marketing)")


def in_fields(job: "Job", fields: list[str]) -> bool:
    if _NOT_TECH.search(job.title):
        return False
    return any(re.search(p, job.title) for f in fields for p in FIELDS.get(f, []))


# עיר בודדת בעברית -> גם השם באנגלית (נמצא בהרצה: "תל אביב" לא תפס "Tel Aviv-Yafo")
CITY_ALIASES = {
    "ירושלים": ["Jerusalem"], "בית שמש": ["Beit Shemesh"], "מבשרת": ["Mevaseret"],
    "מעלה אדומים": ["Maale Adumim"], "מודיעין": ["Modiin", "Modi'in"], "שוהם": ["Shoham"],
    "לוד": ["Lod"], "רמלה": ["Ramla"], "אלעד": ["Elad"], "ראשון לציון": ["Rishon"],
    "רחובות": ["Rehovot"], "נס ציונה": ["Ness Ziona", "Nes Ziona"], "אור יהודה": ["Or Yehuda"],
    "יהוד": ["Yehud"], "רמת גן": ["Ramat Gan"], "גבעתיים": ["Givatayim"],
    "פתח תקווה": ["Petah Tikva", "Petach Tikva"], "בני ברק": ["Bnei Brak"], "תל אביב": ["Tel Aviv"],
}


def expand_areas(areas: list[str]) -> list[str]:
    """["מרכז קרוב", "מודיעין"] -> כל ערי האזור + מודיעין + Modiin."""
    cities = []
    for a in areas:
        for c in REGIONS.get(a, [a]):
            cities += [c, *CITY_ALIASES.get(c, [])]
    return cities


@dataclass
class Job:
    job_id: str            # מזהה ייחודי, למשל "aj-8743346"
    source: str            # "alljobs"
    title: str
    employer: str
    location: str
    experience: float | None   # כמה שנות ניסיון נדרשות. None = לא כתוב
    url: str               # קישור להגשה
    student: bool = False  # משרת סטודנט
    hybrid: bool = False   # כתוב היברידי / מהבית
    masters: bool = False  # דורש תואר שני (חובה, לא "יתרון")
    summary: str = ""      # תקציר התיאור (~500 תווים) - לא נשלח בחיפוש, רק ב-get_saved(job_id)

    def compact(self) -> str:
        """שורה אחת קצרה לכל משרה. זה מה שהמודל רואה (חוסך טוקנים)."""
        exp = "?" if self.experience is None else f"{self.experience:g}y"
        flag = " [סטודנט]" if self.student else ""
        flag += " [היברידי]" if self.hybrid else ""
        flag += " [תואר שני]" if self.masters else ""
        return f"{self.job_id} | {self.title} | {self.employer} | {self.location} | {exp}{flag} | {self.url}"

    def to_dict(self) -> dict:
        return asdict(self)


# ---------- זיהוי שנות ניסיון מתוך טקסט חופשי ----------

_NO_EXP = re.compile(r"(?:ללא|בלי|אין צורך ב)\s*נ(?:י)?סיון")        # "ללא ניסיון" / "ללא נסיון"
_WORD_YEARS = [(re.compile(r"שנתיים"), 2.0),
               (re.compile(r"שנת\s*נ(?:י)?סיון|שנה\s*נ(?:י)?סיון|ניסיון של שנה"), 1.0)]
# "1-2 שנות ניסיון", "3 שנים", "2+ שנות", "4-5 years" -> המספר הראשון (המינימום של הטווח)
_NUM_YEARS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:[-–]\s*\d+)?\s*\+?\s*(?:שנ(?:ות|ים|ה)|(?i:years?))")
# דורש ניסיון רב, בלי מספר -> נחשב כיותר משנתיים. גם תפקידי ניהול/הובלה.
_STRONG = re.compile(r"נ(?:י)?סיון\s+(?:משמעותי|רב|מוכח)|מנוסה|ראש צוות|בכיר"
                     r"|(?i:experienced|senior|\bsr\b\.?|team\s*lead|tech\s*lead|\blead\b|manager|head of|architect|principal)")
STRONG_YEARS = 3.0
# "קצת ניסיון", "ניסיון מועט/בסיסי/קל" -> שנה
_LITTLE = re.compile(r"(?:קצת|מעט)\s+נ(?:י)?סיון|נ(?:י)?סיון\s+(?:מועט|בסיסי|קל|מינימלי)")
# "ניסיון בתחום - יתרון" -> ניסיון לא חובה. (רק אם אין שום דרישה אחרת, ראו parse_experience)
_ADVANTAGE = re.compile(r"נ(?:י)?סיון[^.•\n]{0,40}?(?:יתרון|רצוי)")
# "ג'וניור" / junior -> עד שנה. "בוגרי תואר" / graduate / entry level / משרה ראשונה -> ללא ניסיון.
_JUNIOR = re.compile(r"ג['׳]?וניור|(?i:\bjunior\b)")
_ENTRY = re.compile(r"בוגר(?:י|ות)?\s+תואר|משרה ראשונה|(?i:graduate|entry[\s-]level)")


def parse_experience(text: str) -> float | None:
    """מחזיר כמה שנות ניסיון המשרה דורשת, או None אם לא כתוב.
    אם כתובים כמה מספרים - לוקחים את הגבוה (זו הדרישה האמיתית)."""
    if _NO_EXP.search(text):
        return 0.0
    found = [y for rx, y in _WORD_YEARS if rx.search(text)]
    if re.search(r"נסיון|(?i:experience)", text.replace("ניסיון", "נסיון")):   # מספרים - רק אם מדובר בניסיון
        found += [float(n) for n in _NUM_YEARS.findall(text)]
    if found:
        return max(found)
    if _STRONG.search(text):
        return STRONG_YEARS
    if _ENTRY.search(text):              # בוגרי תואר / משרה ראשונה
        return 0.0
    if _ADVANTAGE.search(text):          # ניסיון מוזכר רק כ"יתרון" -> לא חובה (גם במשרת ג'וניור)
        return 0.0
    if _LITTLE.search(text) or _JUNIOR.search(text):
        return 1.0
    return None


def job_experience(title: str, desc: str) -> float | None:
    """ניסיון למשרה: מהכותרת + התיאור. אם *הכותרת* אומרת Senior/Lead/מנוסה - היא גוברת."""
    exp = parse_experience(f"{title} {desc}")
    if _STRONG.search(title):
        return max(exp or 0.0, STRONG_YEARS)
    return exp


# ---------- זיהוי משרת סטודנט ----------

_STUDENT = re.compile(r"סטודנט")   # תופס גם סטודנטית / סטודנטים / משרת סטודנט


def is_student(text: str) -> bool:
    return bool(_STUDENT.search(text))


# ---------- היברידי / תואר שני ----------

_HYBRID = re.compile(r"היברידי|מהבית|(?i:hybrid|remote|work from home)")
# תואר שני - רק אם *אין* "יתרון/רצוי" מיד אחריו
_MASTERS = re.compile(r"(?:תואר\s+שני|(?i:m\.?sc\b|master'?s?\s+degree|\bmba\b))(?![^.•\n]{0,30}(?:יתרון|רצוי|(?i:advantage|plus)))")


def is_hybrid(text: str) -> bool:
    return bool(_HYBRID.search(text))


def needs_masters(text: str) -> bool:
    return bool(_MASTERS.search(text))


# ---------- סינון ----------

def in_area(job: Job, areas: list[str]) -> bool:
    """מקום לא ידוע ("") - נשאר, מאותה סיבה כמו ניסיון לא ידוע. areas יכול לכלול שמות אזורים."""
    return not job.location or any(c in job.location for c in expand_areas(areas))


def fits_experience(job: Job, max_years: float) -> bool:
    """משרה שלא כתוב בה ניסיון - נשארת (עדיף לא לפספס). בפלט יופיע '?'."""
    return job.experience is None or job.experience <= max_years


def priority(job: Job) -> int:
    """מספר קטן = מופיע ראשון.
    0 = ללא ניסיון | 1 = עד שנה או סטודנט | 2 = עד שנתיים | 9 = לא כתוב"""
    if job.experience == 0:
        return 0
    if job.student or (job.experience is not None and job.experience <= 1):
        return 1
    if job.experience is None:
        return 9
    return 2


def filter_jobs(jobs: list[Job], areas: list[str], max_years: float,
                fields: list[str] | None = None) -> list[Job]:
    fields = DEFAULT_FIELDS if fields is None else fields
    kept = [j for j in jobs if in_fields(j, fields) and in_area(j, areas) and fits_experience(j, max_years)]
    return sorted(kept, key=priority)
