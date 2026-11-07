"""
SDK/tools.py - אותם 5 כלים מ-shared/tools.py, עטופים ב-@tool ובשרת MCP פנימי.

אין כאן לולאה ואין dispatch: Claude Code מפעיל את הכלי בעצמו כשהמודל מבקש.
שגיאה -> {"is_error": True}, והמודל רואה אותה (במקום ש-dispatch יעשה את זה).
השם שהמודל רואה: mcp__jobs__<name>

כל שורה שמחליפה קובץ harness ב-API מסומנת בהערת replaces עם שם הקובץ.
"""
from claude_agent_sdk import create_sdk_mcp_server, tool

from shared.tools import JobTools, TOOL_NAMES, description, input_schema

SERVER = "jobs"
MAX_RESULT_CHARS = 4000


def log(msg: str) -> None:
    print(f"[SDK/tools.py] {msg}")


def _wrap(job_tools: JobTools, name: str):
    """הופך מתודה של JobTools לכלי SDK."""
    @tool(name, description(name), input_schema(name))                     # replaces: tools
    async def handler(args: dict) -> dict:
        log(f"{name}({args})")
        try:
            out = getattr(job_tools, name)(**args)                          # replaces: tools
            return {"content": [{"type": "text", "text": out[:MAX_RESULT_CHARS]}]}   # replaces: tools
        except Exception as e:
            return {"content": [{"type": "text", "text": f"Error: {e}"}], "is_error": True}  # replaces: tools
    return handler


def make_server(job_tools: JobTools):
    """שרת MCP פנימי עם 5 הכלים + רשימת השמות המלאים (בשביל allowed_tools)."""
    tools = [_wrap(job_tools, n) for n in TOOL_NAMES]                       # replaces: tools
    server = create_sdk_mcp_server(name=SERVER, version="1.0.0", tools=tools)  # replaces: tools
    names = [f"mcp__{SERVER}__{n}" for n in TOOL_NAMES]                      # replaces: tools
    return server, names
