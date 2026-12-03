"""
בדיקות offline - בלי מפתח, בלי אינטרנט, בלי כסף.
  FakeClient    - מקריא "תסריט" של תשובות מוכנות מראש, ושומר מה נשלח אליו
  FAKE_LISTING  - דף JobMaster מזויף עם 3 משרות

הרצה (מתיקיית הפרויקט):
    python -m unittest discover -s tests -b -v
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "API")]

from agent import Agent                                   # noqa: E402
from harness.caching import add_breakpoints               # noqa: E402
from harness.compaction import Compactor                  # noqa: E402
from harness.history import History                       # noqa: E402
from harness.loop import run_turn, MAX_STEPS              # noqa: E402
from harness.tokens import TokenMeter                     # noqa: E402
from harness.tools import Dispatcher, schemas             # noqa: E402
from shared.jobs import Job, filter_jobs, parse_experience, DEFAULT_AREAS   # noqa: E402
from shared.tools import JobTools                         # noqa: E402


# ======================= כלי עזר =======================

def usage(i=100, cw=0, cr=0, o=50):
    return NS(input_tokens=i, cache_creation_input_tokens=cw, cache_read_input_tokens=cr, output_tokens=o)


def reply(*blocks, stop="end_turn", u=None):
    return NS(stop_reason=stop, content=list(blocks), usage=u or usage())


def text(t):
    return {"type": "text", "text": t}


def tool_use(id_, name, **inp):
    return {"type": "tool_use", "id": id_, "name": name, "input": inp}


class FakeClient:
    """client מדומה: מחזיר את התשובות מהתסריט לפי הסדר, ושומר כל בקשה."""
    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.messages = self

    def create(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs, default=str)))   # עותק מלא
        return self.script.pop(0)


def _job(num, title, loc, desc):
    """משרה בפורמט של דף תוצאות AllJobs (מצומצם)."""
    return (f'<a href="/Search/UploadSingle.aspx?JobID={num}" class="N"><h2>{title}</h2></a>'
            f'<div class="T14"><a href="#">מעסיק</a></div>'
            f'<div class="job-content-top-location"><b>מיקום המשרה: </b>{loc}</div>'
            f'<div class="job-content-top-desc AR RTL"><div>{desc}</div></div> לעוד משרות')


FAKE_LISTING = "<html>" + "".join([
    _job(111, "Junior Python Developer", "ירושלים", "ללא ניסיון"),
    _job(222, "Senior Backend Developer", "ירושלים", "לפחות 5 שנות ניסיון"),
    _job(333, "Data Analyst", "חיפה", "ללא ניסיון"),
    _job(444, "מזכירה", "ירושלים", "ללא ניסיון"),            # לא תחום טכנולוגי -> מסוננת
]) + "</html>"


def make_data_dir() -> Path:
    d = Path(tempfile.mkdtemp())
    (d / "snapshots").mkdir()
    (d / "snapshots" / "alljobs_dev.html").write_text(FAKE_LISTING, encoding="utf-8")
    return d


# ======================= loop.py =======================

class TestLoop(unittest.TestCase):
    def test_all_tool_results_in_one_message_with_is_error(self):
        client = FakeClient([
            reply(tool_use("a", "ok_tool"), tool_use("b", "bad_tool"), stop="tool_use"),
            reply(text("done")),
        ])
        dispatch = lambda n, i: ("fine", False) if n == "ok_tool" else ("boom", True)
        msgs = [{"role": "user", "content": "hi"}]
        r = run_turn(client, {"model": "m"}, msgs, dispatch)

        self.assertEqual(r.text, "done")
        self.assertEqual(r.model_calls, 2)
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant", "user", "assistant"])
        results = msgs[2]["content"]                       # הודעה אחת עם שתי התוצאות
        self.assertEqual([b["tool_use_id"] for b in results], ["a", "b"])
        self.assertNotIn("is_error", results[0])
        self.assertTrue(results[1]["is_error"])

    def test_stops_after_max_steps(self):
        client = FakeClient([reply(tool_use(str(i), "t"), stop="tool_use") for i in range(MAX_STEPS)])
        r = run_turn(client, {}, [{"role": "user", "content": "x"}], lambda n, i: ("", False))
        self.assertEqual(r.stop_reason, "max_steps")
        self.assertEqual(r.model_calls, MAX_STEPS)


# ======================= tools.py =======================

class TestTools(unittest.TestCase):
    def setUp(self):
        self.d = make_data_dir()
        self.dispatch = Dispatcher(JobTools(self.d, "snapshot"))

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_schemas_have_five_tools_in_fixed_order(self):
        self.assertEqual([s["name"] for s in schemas()],
                         ["search_jobs", "save_job", "mark_applied", "set_preference", "get_saved"])

    def test_errors_become_is_error_not_crash(self):
        for name, inp in [("save_job", {"job_id": "aj-000"}), ("save_job", {}),
                          ("set_preference", {"key": "max_years", "value": "הרבה"}), ("fly", {})]:
            out, is_error = self.dispatch(name, inp)
            self.assertTrue(is_error, name)
            self.assertTrue(out.startswith("Error"))

    def test_deadline_saved_and_details(self):
        self.dispatch("search_jobs", {})
        out, err = self.dispatch("save_job", {"job_id": "aj-111", "deadline": "יום חמישי"})
        self.assertTrue(err)                                   # לא תאריך -> שגיאה, המודל יתקן
        out, err = self.dispatch("save_job", {"job_id": "aj-111", "deadline": "2026-11-12"})
        self.assertFalse(err)
        state = json.loads((self.d / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["saved_jobs"]["aj-111"]["deadline"], "2026-11-12")
        out, err = self.dispatch("get_saved", {"job_id": "aj-111"})
        self.assertIn("summary: ללא ניסיון", out)

    def test_search_filters_area_and_experience(self):
        out, is_error = self.dispatch("search_jobs", {})
        self.assertFalse(is_error)
        self.assertIn("aj-111", out)          # ירושלים, ללא ניסיון, פיתוח
        self.assertNotIn("aj-222", out)       # 5 שנים
        self.assertNotIn("aj-333", out)       # חיפה
        self.assertNotIn("aj-444", out)       # מזכירה - לא בתחום


# ======================= history.py =======================

class TestHistory(unittest.TestCase):
    def test_append_only_and_load_after_compaction(self):
        d = Path(tempfile.mkdtemp())
        h = History(d, "s1")
        for i in range(4):
            h.append_message({"role": "user", "content": f"m{i}"})
        first_lines = h.path.read_text(encoding="utf-8")
        h.append_compaction("SUMMARY", upto=4)
        h.append_message({"role": "user", "content": "m4"})

        self.assertTrue(h.path.read_text(encoding="utf-8").startswith(first_lines))   # לא נמחק כלום
        self.assertEqual(len(h.all_messages()), 5)
        loaded = History(d, "s1").load()
        self.assertIn("SUMMARY", loaded[0]["content"])
        self.assertEqual([m["content"] for m in loaded[1:]], ["m4"])
        shutil.rmtree(d)


# ======================= caching.py =======================

class TestCaching(unittest.TestCase):
    def test_two_breakpoints_and_original_untouched(self):
        msgs = [{"role": "user", "content": "a"}, {"role": "assistant", "content": [text("b")]},
                {"role": "user", "content": [text("c")]}]
        before = json.dumps(msgs)
        req = add_breakpoints({"system": "S", "messages": msgs})
        self.assertIn("cache_control", req["system"][0])
        self.assertIn("cache_control", req["messages"][-1]["content"][-1])
        self.assertEqual(json.dumps(req).count("cache_control"), 2)
        self.assertEqual(json.dumps(msgs), before)


# ======================= tokens.py =======================

class TestTokens(unittest.TestCase):
    def test_cost_and_cache_pct(self):
        m = TokenMeter("claude-opus-5-5")
        m.start_turn("t")
        m.on_response(NS(usage=usage(i=1_000_000, cw=0, cr=1_000_000, o=1_000_000)))
        t = m.end_turn()
        self.assertAlmostEqual(t["cost_usd"], 4.00 + 0.20 + 20.00)
        self.assertEqual(t["cache_pct"], 50.0)
        self.assertEqual(m.context_tokens, 2_000_000)


# ======================= compaction.py =======================

class TestCompaction(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.h = History(self.d, "s1")
        self.msgs = [{"role": "user", "content": "a"}, {"role": "assistant", "content": [text("b")]}]
        for m in self.msgs:
            self.h.append_message(m)

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_below_threshold_does_nothing(self):
        c = Compactor(FakeClient([]), {}, self.h, threshold=1000)
        self.assertIs(c.maybe_compact(self.msgs, 10), self.msgs)

    def test_not_in_middle_of_tool_round(self):
        mid = self.msgs + [{"role": "assistant", "content": [tool_use("x", "t")]}]
        c = Compactor(FakeClient([]), {}, self.h, threshold=1)
        self.assertIs(c.maybe_compact(mid, 999), mid)

    def test_replaces_everything_with_summary(self):
        c = Compactor(FakeClient([reply(text("<summary>S!</summary>"))]), {}, self.h, threshold=1)
        new = c.maybe_compact(self.msgs, 999)
        self.assertEqual(len(new), 1)
        self.assertIn("S!", new[0]["content"])
        self.assertEqual(len(self.h.all_messages()), 2)          # המחברת שלמה


# ======================= shared/jobs.py =======================

class TestJobs(unittest.TestCase):
    def test_parse_experience(self):
        cases = {"ללא ניסיון": 0, "קצת ניסיון": 1, "ניסיון בתחום - יתרון": 0, "1-2 שנות ניסיון": 1,
                 "ניסיון של 3 שנים - חובה. ניסיון ב-SAP יתרון": 3, "דרוש/ה מנוסה": 3, "ניסיון בתפעול": None}
        for t, want in cases.items():
            self.assertEqual(parse_experience(t), want, t)

    def test_junior_with_experience_as_advantage(self):
        """נמצא בבדיקה על כל הצילום: "ג'וניור" נבדק לפני "יתרון", אז ניסיון שהוא רק יתרון יצא שנה."""
        self.assertEqual(parse_experience("מהנדס ביצוע ג'וניור. נסיון עד שנה-יתרון"), 0)
        self.assertEqual(parse_experience("מפתח/ת ג'וניור"), 1)

    def test_title_level_follows_stated_requirement(self):
        """"Software Engineer II" היא דרגת כניסה: המודעה דורשת שנה, וזה מה שצריך לצאת."""
        from shared.jobs import job_experience
        self.assertEqual(job_experience("Software Engineer II, Mobile iOS",
                                         "Minimum qualifications: 1 year of experience with software development"), 1)

    def test_masters_hybrid_fields(self):
        from shared.jobs import needs_masters, is_hybrid, in_fields
        self.assertTrue(needs_masters("דרישות: תואר שני במדעי המחשב"))
        self.assertFalse(needs_masters("תואר שני - יתרון"))
        self.assertTrue(is_hybrid("Hybrid, ISR"))
        J = lambda t: Job("x", "s", t, "e", "", None, "u")
        self.assertTrue(in_fields(J("Junior QA AI Automation Engineer"), ["AI"]))
        self.assertFalse(in_fields(J("מפתח/ת למידה"), ["פיתוח"]))         # לא תכנות

    def test_single_hebrew_city_matches_english_location(self):
        """באג שנמצא בהרצה האמיתית: areas=["תל אביב"] לא תפס "Tel Aviv-Yafo"."""
        from shared.jobs import in_area
        self.assertTrue(in_area(Job("x", "s", "AI Engineer", "e", "Tel Aviv-Yafo", 3, "u"), ["תל אביב"]))
        self.assertFalse(in_area(Job("x", "s", "AI Engineer", "e", "Haifa", 3, "u"), ["תל אביב"]))

    def test_priority_order(self):
        J = lambda i, e, st=False: Job(i, "t", "Developer", "y", "ירושלים", e, "u", st)
        got = [j.job_id for j in filter_jobs([J("2y", 2), J("?", None), J("1y", 1), J("0y", 0), J("3y", 3)],
                                             DEFAULT_AREAS, 2)]
        self.assertEqual(got, ["0y", "1y", "2y", "?"])


# ======================= agent.py: סשן 2 זוכר מהדיסק =======================

class TestAgentSessions(unittest.TestCase):
    def test_session2_new_agent_recalls_from_disk(self):
        d = make_data_dir()
        client = FakeClient([
            reply(tool_use("a", "search_jobs"), stop="tool_use"),
            reply(tool_use("b", "save_job", job_id="aj-111", note="טוב"),
                  tool_use("c", "set_preference", key="max_years", value=1), stop="tool_use"),
            reply(text("שמרתי ועדכנתי")),
            reply(text("יש לך משרה שמורה: aj-111")),            # סשן 2
        ])
        a1 = Agent(client, d, "snapshot")
        r1 = a1.ask("תמצאי ותשמרי", "s1")
        self.assertEqual(r1["tools_called"], ["search_jobs", "save_job", "set_preference"])

        state = json.loads((d / "state.json").read_text(encoding="utf-8"))
        self.assertIn("aj-111", state["saved_jobs"])
        self.assertEqual(state["preferences"]["max_years"], 1)

        a2 = Agent(client, d, "snapshot")                          # מופע חדש, מחברת חדשה
        self.assertEqual(a2.messages, [])
        a2.ask("מה שמרתי?", "s2")
        memory_block = client.requests[-1]["messages"][-1]["content"][0]["text"]
        self.assertIn("aj-111", memory_block)
        self.assertIn("max_years=1", memory_block)
        shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
