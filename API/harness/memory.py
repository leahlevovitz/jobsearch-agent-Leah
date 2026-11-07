"""
memory.py - הזיכרון בין סשנים: איפה הוא, ומה שולפים ממנו למודל.

איפה:  data/state.json  (נכתב ע"י shared/store.py - העדפות, משרות שמורות, היסטוריית שינויים)
מה:    לא את כל הקובץ! רק תקציר קצר (brief):
         - ההעדפות הנוכחיות
         - 3 השינויים האחרונים בהעדפות  (כדי לזהות בקשה שסותרת משהו שנשמר)
         - עד 5 משרות שמורות שעוד לא הוגשו
         - ספירות
       כל השאר - המודל שולף בעצמו עם הכלי get_saved, רק כשצריך.
"""
from shared.store import Store

MAX_OPEN_JOBS = 5
MAX_PREF_CHANGES = 3


def log(msg: str) -> None:
    print(f"[harness/memory.py] {msg}")


class Memory:
    def __init__(self, store: Store):
        self.store = store
        log(f"memory file: {store.path}")

    def brief(self) -> str:
        """תקציר קצר של הזיכרון, לכניסה לקונטקסט (context.py מחליט איפה)."""
        s = self.store.state
        p = s["preferences"]
        saved = list(s["saved_jobs"].values())
        open_jobs = [j for j in saved if not j.get("applied_at")]
        applied = len(saved) - len(open_jobs)

        lines = [
            f"preferences: areas={p['areas']} max_years={p['max_years']:g} fields={p.get('fields')} "
            f"no_masters={p.get('no_masters')} exclude={p['exclude']}",
            f"counts: saved={len(saved)} (open={len(open_jobs)}, applied={applied}), seen_jobs={len(s['seen_ids'])}",
        ]
        changes = s["pref_history"][-MAX_PREF_CHANGES:]
        if changes:
            lines.append("recent preference changes (oldest first):")
            lines += [f"  {c['at'][:10]} {c['key']}: {c['old']} -> {c['new']}" for c in changes]
        if open_jobs:
            lines.append("saved, not applied yet:")
            for j in open_jobs[-MAX_OPEN_JOBS:]:
                note = f" (note: {j['note']})" if j.get("note") else ""
                due = f" | APPLY BY {j['deadline']}" if j.get("deadline") else ""
                lines.append(f"  {j['job_id']} | {j['title'][:50]} | {j['location']}{due}{note}")
            if len(open_jobs) > MAX_OPEN_JOBS:
                lines.append(f"  (+{len(open_jobs) - MAX_OPEN_JOBS} more - use get_saved)")

        text = "\n".join(lines)
        log(f"brief: {len(lines)} lines, {len(text)} chars")
        return text
