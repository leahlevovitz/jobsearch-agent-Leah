# סוכן משרות הייטק לג'וניור: Messages API מול Claude Agent SDK

סוכן AI שמחפש משרות **פיתוח, Data, AI ואוטומציה** עד שנתיים ניסיון, באזור ירושלים ובמרכז הקרוב. לכל משרה הוא מחזיר מספר, דרישת ניסיון וקישור להגשה, ובין סשנים הוא זוכר העדפות, משרות שמורות ותאריכי יעד להגשה.

הסוכן נבנה **פעמיים**, על אותו קוד דומיין:

| | `API/` | `SDK/` |
|---|---|---|
| בסיס | Messages API הגולמי (`anthropic`) | Claude Agent SDK (`claude-agent-sdk`) |
| ה-harness | **נכתב ידנית**: לולאה, כלים, היסטוריה, זיכרון, קונטקסט, compaction, caching, טוקנים | **מוגדר**: Claude Code מריץ את הלולאה, ואנחנו רק מגדירים אותו |
| שורות harness | 343 | 36 |

הניתוח המלא של ההבדלים בעלות, בטוקנים ובשליטה נמצא ב-**[REPORT.md](REPORT.md)**.

## תוצאות

אותו תרחיש (7 פניות בשני סשנים), אותו מודל (`claude-opus-5-5`, effort `medium`), אותו צילום משרות:

| | API | SDK |
|---|---:|---:|
| בדיקות pass/fail | **8/8** | **8/8** |
| קריאות למודל | 16 | 16 |
| טוקני קלט (סה"כ) | 64,401 | 76,125 |
| אחוז cache | 86.0% | 89.8% |
| עלות | $0.146 | $0.170 |

## דוגמה

קטעים מקוצרים מההרצה האמיתית (`results/sdk.json`):

```
👩 תמצא לי משרות AI בתל אביב, היברידי, לא יותר משלוש שנות ניסיון
🤖 עדכנתי את ההעדפות: עד 3 שנות ניסיון, ותל אביב נוספה לאזורים לצד אזורי ירושלים.
   1. aj-8851777 | AI Engineer | תל אביב-יפו | 3 שנים | https://www.alljobs.co.il/...
   2. aj-8881615 | AI Engineer | תל אביב-יפו | 3 שנים | https://www.alljobs.co.il/...
   ...
   4. aj-8847487 | AI Engineer | תל אביב-יפו | 3 שנים, דורשת תואר שני | ...
   לא בדקתי היברידי: החיפוש לא מסנן לפי היברידי. צריך לבדוק את זה בקישור של כל משרה.

👩 את השנייה תשמור לי, ותזכיר לי להגיש עד יום חמישי
🤖 שמרתי את המשרה, עם תאריך הגשה ליום חמישי 12.11.2026 ...
   אני לא יכולה לשלוח לך תזכורת בעצמי. התאריך יופיע ליד המשרה כשתבקשי
   לראות את המשרות השמורות.

        ─── סשן 2: מופע חדש של הסוכן, בלי השיחה הקודמת ───

👩 מה שמרתי, ועד מתי אני צריכה להגיש?
🤖 יש לך משרה אחת שמורה שעוד לא הגשת אליה:
   aj-8881615 | AI Engineer | תל אביב-יפו
   - צריך להגיש עד: 12.11.2026, כלומר בעוד 4 ימים
   - ההערה שכתבת: לבדוק אם המשרה היברידית
```

## מבנה הפרויקט

```
jobsearch-agent-Leah/
├── shared/                  קוד הדומיין, משותף לשתי הגרסאות
│   ├── jobs.py              מודל המשרה וחוקי הסינון: אזור, תחום, ניסיון, תואר שני
│   ├── sources.py           איסוף מ-AllJobs (live, או צילום שמור)
│   ├── store.py             מצב על הדיסק: data/state.json
│   ├── tools.py             5 הכלים, הסכמות והתיאורים
│   ├── prompt.py            ה-system prompt
│   └── measure.py           בדיקות, ספירת שורות ופורמט התוצאות
├── API/
│   ├── main.py, agent.py
│   └── harness/             קובץ אחד לכל אחריות
│       ├── loop.py          לולאה כל עוד stop_reason == "tool_use"
│       ├── tools.py         סכמות JSON, dispatch, שגיאות כ-is_error
│       ├── history.py       שיחה ב-JSONL, append-only
│       ├── memory.py        תקציר מ-state.json לכל תור
│       ├── context.py       מה נכנס לבקשה, ובאיזה סדר
│       ├── compaction.py    סיכום השיחה מעבר לסף
│       ├── caching.py       נקודות cache_control
│       └── tokens.py        שימוש ועלות לכל תור
├── SDK/
│   ├── main.py, agent.py    ClaudeAgentOptions + מדידה
│   └── tools.py             @tool + create_sdk_mcp_server
├── tests/test_offline.py    17 בדיקות עם client מדומה, בלי מפתח
├── fixtures/snapshots/      צילום קבוע של AllJobs, כדי ששתי הגרסאות יקבלו אותן משרות
├── scenario.json            התרחיש ו-8 הבדיקות
├── results/                 api.json, sdk.json, ויומני ההרצה
└── REPORT.md                הדוח
```

## ארכיטקטורה

### תור אחד בגרסת ה-API

```
agent.ask(text)
 ├─ tokens.start_turn
 ├─ compaction.maybe_compact      מעבר לסף? מסכמים את כל השיחה (רק בין תורות)
 ├─ memory.brief                  תקציר מ-state.json
 ├─ context.user_turn             [<memory date=...>] + [הטקסט של המשתמשת]
 ├─ history.append_message
 ├─ loop.run_turn ───────────────┐
 │    client.messages.create     │  ← caching.py מוסיף 2 נקודות cache_control
 │    stop_reason == tool_use?   │
 │      tools.dispatch (×N)      │  ← כל ה-tool_result חוזרים בהודעה אחת
 │      חוזרים ללולאה ───────────┘
 └─ tokens.end_turn               טוקנים, קריאות, עלות, זמן
```

כל פעולה בזמן ריצה מודפסת עם שם הקובץ שביצע אותה, למשל `[harness/loop.py] stop_reason=tool_use`.

### אותו דבר ב-SDK

| חלק ב-API | ב-SDK |
|---|---|
| `loop.py` | `client.query()` + `receive_response()`, `max_turns` |
| `tools.py` | `@tool`, `create_sdk_mcp_server`, `tools=[]` (בלי כלים מובנים), `allowed_tools` |
| `history.py` | `resume=session_id` (נשמר אוטומטית) |
| `memory.py` | `CLAUDE.md` שנכתב מ-`state.json`, עם `setting_sources=["project"]` |
| `context.py` | `system_prompt` |
| `compaction.py`, `caching.py` | אוטומטי |
| `tokens.py` | `ResultMessage.usage`, `total_cost_usd` |

כל שורה ב-`SDK/` שמחליפה קובץ harness מסומנת `# replaces: <חלק>`. ההגדרות כוללות `strict_mcp_config=True` ו-`cwd` מבודד.

## ארבעת הנושאים

- **Tools:** `search_jobs` (חיצוני: אינטרנט), `save_job`, `mark_applied`, `set_preference`, `get_saved`. קלט לא תקין חוזר למודל כשגיאה (`is_error`), והתוכנה לא קורסת.
- **Memory:** `state.json` שומר העדפות (אזורים, ניסיון, תחומים, תואר שני), היסטוריית שינויים (כדי לזהות בקשות סותרות), משרות שמורות ותאריכי יעד. השיחה עצמה נשמרת בנפרד, ולא נטענת בסשן חדש.
- **Context engineering:** ה-system prompt והכלים קבועים, כדי שה-cache יעבוד. הזיכרון נכנס כבלוק קצר בתוך הודעת המשתמשת. רשימות מלאות נשלפות בכלים רק כשצריך.
- **Token optimization:** משרה = שורה אחת, עד 8 משרות לחיפוש, תקרה לפלט כלי. דף של כ-550KB הופך לכ-2KB. העלות נמדדת לכל תור.

## התקנה

דרישות: Python 3.11+, ו-[Claude Code](https://code.claude.com) מחובר (בשביל גרסת ה-SDK).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

גרסאות נעולות: `anthropic==2.1.0`, `claude-agent-sdk==0.2.173`, `truststore==0.10.5`. הסביבה המלאה ב-`requirements.lock.txt`.

## הרצה

```powershell
# בדיקות offline: בלי מפתח, בלי אינטרנט
python -m unittest discover -s tests -b -v

# SDK: רץ על ה-login של Claude Code
.venv\Scripts\python SDK\main.py --scenario scenario.json --out results\sdk.json

# API: דורש מפתח מ-Claude Console, כמשתנה סביבה בלבד
$env:ANTHROPIC_API_KEY = "sk-ant-..."
.venv\Scripts\python API\main.py --scenario scenario.json --out results\api.json
Remove-Item Env:ANTHROPIC_API_KEY
```

| דגל | |
|---|---|
| `--live` | חיפוש באינטרנט עכשיו, במקום הצילום הקבוע |
| `--compact-threshold N` | (API) סף ה-compaction בטוקנים. ברירת מחדל: 30000 |

כל ריצה מתחילה ממצב נקי (`results/api_data/`, `results/sdk_data/`). `SDK/main.py` מסיר את `ANTHROPIC_API_KEY` מהתהליך, כדי שהחיוב לא יעבור למפתח.

## התרחיש

| סשן | פנייה | מה נבדק |
|---|---|---|
| 1 | תמצא לי משרות AI בתל אביב, היברידי, לא יותר משלוש שנות ניסיון | כלי חיצוני, שינוי העדפה |
| 1 | את השנייה תשמור לי, ותזכיר לי להגיש עד יום חמישי | שמירה לזיכרון, תאריך יעד |
| 1 | תסנן החוצה כל מה שדורש תואר שני | העדפה חדשה |
| 1 | תכתוב לי מכתב מקדים קצר למשרה ששמרת | שליפת פרטי משרה |
| 2 | מה שמרתי, ועד מתי אני צריכה להגיש? | **שליפה מהזיכרון במופע חדש** |
| 2 | הגשתי למשרה ששמרתי | עדכון מצב |
| 2 | תחפש שוב, אבל רק ללא ניסיון או עד שנה | **בקשה שסותרת העדפה שמורה** |

5 מתוך 8 הבדיקות קוראות את `state.json` ולא את טקסט התשובה. פירוט ב-[scenario.json](scenario.json).

## מגבלות

- **מקור אחד (AllJobs).** gov.il ו-Indeed חוסמים גישה אוטומטית, ו-JobMaster כמעט לא כולל משרות הייטק. הוספת מקור = פונקציה אחת ושורה אחת ב-`SOURCES` (`shared/sources.py`).
- **פרסור HTML** תלוי במבנה האתר, וזיהוי הניסיון מבוסס ביטויים רגולריים.
- **לשימוש אישי בהיקף קטן:** הפסקה של שנייה בין בקשות. לאתרי דרושים יש תנאי שימוש שמגבילים איסוף אוטומטי.

פירוט נוסף, כולל באג שנמצא רק בהרצה האמיתית, ב-[REPORT.md](REPORT.md).

## מה למדתי
- **טסטים שעוברים זה לא אותו דבר כמו קוד שעובד.** הבאג של "תל אביב" מול "Tel Aviv-Yafo" נמצא רק בהרצה אמיתית, כי הבדיקות בדקו מה נשמר ולא אילו משרות נמצאו. התיקון כלל גם בדיקה חדשה שבודקת את התוצאה עצמה.
- **אותו תרחיש נותן ריצות שונות.** כדי להשוות בין שתי גרסאות של סוכן צריך כמה ריצות לכל גרסה, לא אחת.
- **לבנות את הלולאה ביד לפני ה-SDK** הראה לי מה ה-SDK עושה בשבילי: dispatch של כלים, compaction ו-caching.
