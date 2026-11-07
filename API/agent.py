"""
agent.py - מרכיב את 8 חלקי ה-harness לסוכן אחד.

לא עושה כמעט כלום בעצמו - רק מחבר:
  ask(text):
    tokens.start_turn -> compaction.maybe_compact -> memory.brief -> context.user_turn
    -> history.append -> loop.run_turn (caching בתוך ה-client, tools.dispatch, tokens, history)
    -> tokens.end_turn

ה-client מגיע מבחוץ: main.py נותן anthropic.Anthropic(), הבדיקות נותנות client מדומה.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # תיקיית הפרויקט (בשביל shared/)
for p in (ROOT, ROOT / "API"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from shared.tools import JobTools                                # noqa: E402
from harness.caching import CachingClient                        # noqa: E402
from harness.compaction import Compactor, DEFAULT_THRESHOLD      # noqa: E402
from harness.context import base_request, user_turn              # noqa: E402
from harness.history import History                              # noqa: E402
from harness.loop import run_turn                                # noqa: E402
from harness.memory import Memory                                # noqa: E402
from harness.tokens import TokenMeter                            # noqa: E402
from harness.tools import Dispatcher, schemas                    # noqa: E402

MODEL = "claude-opus-5-5"
EFFORT = "medium"          # אותו effort בשתי הגרסאות (דרישת התרגיל)
MAX_TOKENS = 16000


def log(msg: str) -> None:
    print(f"[agent.py] {msg}")


class Agent:
    def __init__(self, client, data_dir: Path, mode: str = "live",
                 session_id: str | None = None, compact_threshold: int = DEFAULT_THRESHOLD):
        log(f"new agent: data={data_dir} mode={mode}")
        self.job_tools = JobTools(data_dir, mode)                 # shared/: כלים + store
        self.memory = Memory(self.job_tools.store)                # זיכרון בין סשנים
        self.history = History(data_dir, session_id)              # המחברת
        self.messages = self.history.load()                       # resume: ממשיכים מהמחברת
        self.meter = TokenMeter(MODEL)
        self.client = CachingClient(client)                       # מוסיף סימניות cache
        self.request = base_request(MODEL, EFFORT, MAX_TOKENS, schemas())
        self.dispatch = Dispatcher(self.job_tools)
        self.compactor = Compactor(self.client, self.request, self.history,
                                   compact_threshold, on_response=self.meter.on_response)

    @property
    def session_id(self) -> str:
        return self.history.session_id

    def ask(self, text: str, label: str = "") -> dict:
        """תור אחד. מחזיר את התשובה + המדידות של התור."""
        self.meter.start_turn(label or text[:30])
        self.messages = self.compactor.maybe_compact(self.messages, self.meter.context_tokens)

        msg = user_turn(text, self.memory.brief())
        self.messages.append(msg)
        self.history.append_message(msg)

        result = run_turn(self.client, self.request, self.messages, self.dispatch,
                          on_response=self.meter.on_response,
                          on_message=self.history.append_message)

        record = self.meter.end_turn(tools_called=result.tools_called, stop_reason=result.stop_reason)
        log(f"answer: {len(result.text)} chars")
        return {"answer": result.text, **record}
