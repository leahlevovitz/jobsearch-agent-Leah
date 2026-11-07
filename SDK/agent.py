"""
SDK/agent.py - אותו סוכן, על Claude Agent SDK. כאן *מגדירים*, לא כותבים harness.

Claude Code מריץ: הלולאה, הפעלת הכלים, שמירת השיחה, compaction, caching.
אנחנו מגדירים: system prompt, 5 כלים בלבד, זיכרון (CLAUDE.md), ומודדים.

כל שורה שמחליפה קובץ harness ב-API מסומנת בהערת replaces עם שם הקובץ.
"""
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "SDK"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient,   # noqa: E402
                              ResultMessage, ToolUseBlock, TextBlock)
from shared.prompt import SYSTEM_PROMPT                                                # noqa: E402
from shared.tools import JobTools                                                      # noqa: E402
from tools import make_server                                                          # noqa: E402

MODEL = "claude-opus-5-5"
EFFORT = "medium"            # אותו מודל ואותו effort כמו ב-API
MAX_TURNS = 10
PRICES = {"input": 4.00, "cache_write": 5.00, "cache_read": 0.20, "output": 20.00}   # כמו ב-API/tokens.py
PRICE_CACHE_WRITE_1H = 8.00   # Claude Code כותב cache לשעה (x2) - לא בשליטתנו


def log(msg: str) -> None:
    print(f"[SDK/agent.py] {msg}")


def write_memory_file(job_tools: JobTools, cwd: Path) -> None:
    """הזיכרון: תקציר מ-state.json -> CLAUDE.md. Claude Code טוען אותו לבד בתחילת הסשן."""
    p, saved = job_tools.store.prefs, job_tools.store.saved_jobs()                  # replaces: memory
    lines = [f"today: {date.today().isoformat()}",                                  # replaces: memory
             f"preferences: areas={p['areas']} max_years={p['max_years']:g} fields={p.get('fields')} "  # replaces: memory
             f"no_masters={p.get('no_masters')} exclude={p['exclude']}"]            # replaces: memory
    lines += [f"recent change: {c['key']}: {c['old']} -> {c['new']}"                 # replaces: memory
              for c in job_tools.store.state["pref_history"][-3:]]                  # replaces: memory
    lines += [f"saved (open): {s['job_id']} | {s['title'][:50]} | {s['location']} | APPLY BY {s.get('deadline')}"  # replaces: memory
              for s in saved if not s.get("applied_at")][-5:]                       # replaces: memory
    (cwd / "CLAUDE.md").write_text("<memory>\n" + "\n".join(lines) + "\n</memory>\n", encoding="utf-8")  # replaces: memory
    log(f"CLAUDE.md written ({len(lines)} lines)")


class SDKAgent:
    def __init__(self, data_dir: Path, mode: str = "live", resume: str | None = None):
        self.job_tools = JobTools(data_dir, mode)
        write_memory_file(self.job_tools, data_dir)
        server, tool_names = make_server(self.job_tools)
        self.options = ClaudeAgentOptions(
            model=MODEL, effort=EFFORT,
            system_prompt=SYSTEM_PROMPT,                    # replaces: context
            tools=[],                                       # replaces: tools  (בלי Bash/Read/Write של Claude Code)
            mcp_servers={"jobs": server},                   # replaces: tools
            allowed_tools=tool_names,                       # replaces: tools
            strict_mcp_config=True,                         # רק השרת שלנו
            setting_sources=["project"],                    # replaces: memory  (טוען את CLAUDE.md מ-cwd)
            cwd=str(data_dir),                              # בידוד: רץ בתיקיית הנתונים, לא בפרויקט
            permission_mode="dontAsk",                      # מה שלא ב-allowed_tools נדחה, בלי לשאול
            max_turns=MAX_TURNS,                            # replaces: loop  (הגנה מאינסוף)
            resume=resume,                                  # replaces: history
        )
        self.client = ClaudeSDKClient(options=self.options)
        self.session_id = resume
        self._prev_sdk_cost = 0.0
        log(f"options: model={MODEL} effort={EFFORT} tools={tool_names} strict_mcp_config=True")

    async def __aenter__(self):
        await self.client.connect()
        return self

    async def __aexit__(self, *exc):
        await self.client.disconnect()

    async def ask(self, text: str, label: str = "") -> dict:
        t0 = time.perf_counter()
        await self.client.query(text)                                   # replaces: loop
        answer, tools_called, call_ids = [], [], set()
        result = None
        async for msg in self.client.receive_response():                # replaces: loop
            if isinstance(msg, AssistantMessage):
                call_ids.add(msg.message_id)                            # replaces: tokens  (קריאה = message_id שונה)
                for b in msg.content:
                    if isinstance(b, ToolUseBlock):
                        tools_called.append(b.name.split("__")[-1])
                    elif isinstance(b, TextBlock):
                        answer.append(b.text)
            elif isinstance(msg, ResultMessage):
                result = msg
        return self._record(label or text[:30], result, answer, tools_called, call_ids, t0)

    def _record(self, label, result, answer, tools_called, call_ids, t0) -> dict:
        u = result.usage or {}                                                         # replaces: tokens
        tok = {"input": u.get("input_tokens", 0) or 0,                                 # replaces: tokens
               "cache_write": u.get("cache_creation_input_tokens", 0) or 0,            # replaces: tokens
               "cache_read": u.get("cache_read_input_tokens", 0) or 0,                 # replaces: tokens
               "output": u.get("output_tokens", 0) or 0}                               # replaces: tokens
        total_in = tok["input"] + tok["cache_write"] + tok["cache_read"]
        cw_1h = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0) or 0  # replaces: tokens
        cost = (sum(tok[k] * PRICES[k] for k in tok)                                   # replaces: tokens
                + cw_1h * (PRICE_CACHE_WRITE_1H - PRICES["cache_write"])) / 1e6        # replaces: tokens
        sdk_cost = (result.total_cost_usd or 0) - self._prev_sdk_cost                  # replaces: tokens  (מצטבר -> הפרש)
        self._prev_sdk_cost = result.total_cost_usd or 0
        self.session_id = result.session_id                                            # replaces: history
        rec = {"turn": label, "model_calls": len(call_ids), **tok,
               "seconds": round(time.perf_counter() - t0, 2),
               "cache_write_1h": cw_1h,
               "cost_usd": round(cost, 5),
               "sdk_reported_cost_usd": round(sdk_cost, 5),
               "cache_pct": round(100 * tok["cache_read"] / total_in, 1) if total_in else 0.0,
               "tools_called": tools_called, "stop_reason": result.subtype,
               "num_turns": result.num_turns, "session_id": result.session_id,
               "answer": (result.result or "\n".join(answer)).strip()}
        log(f"turn '{label}': {rec['model_calls']} calls, ${rec['cost_usd']} "
            f"(sdk says ${rec['sdk_reported_cost_usd']}), cache {rec['cache_pct']}%, tools={tools_called}")
        return rec
