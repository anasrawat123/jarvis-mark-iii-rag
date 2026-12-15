import json
import platform
import shutil
import sqlite3
import subprocess
import urllib.request
from pathlib import Path
from typing import Any, Callable


OLLAMA_URL = "http://127.0.0.1:11434/api/chat"


def get_system_vitals() -> str:
    """Return real-time local machine vitals (disk, OS, battery/uptime)."""
    total, used, free = shutil.disk_usage("/")
    free_gb = round(free / (1024**3), 1)
    total_gb = round(total / (1024**3), 1)
    try:
        uptime_out = subprocess.check_output(["uptime"], text=True).strip()
    except Exception:
        uptime_out = "uptime unavailable"
    return (
        f"OS: {platform.system()} {platform.release()} ({platform.machine()}) | "
        f"Storage Free: {free_gb} GB / {total_gb} GB | {uptime_out}"
    )


def open_local_app(app_name: str) -> str:
    """Safely open a whitelisted macOS application."""
    allowed = {
        "safari": "Safari",
        "terminal": "Terminal",
        "finder": "Finder",
        "notes": "Notes",
        "calculator": "Calculator",
        "vscode": "Visual Studio Code",
        "visual studio code": "Visual Studio Code",
        "music": "Music",
    }
    key = app_name.strip().lower()
    target = allowed.get(key)
    if not target:
        return f"Blocked or unknown app '{app_name}'. Allowed: {', '.join(sorted(set(allowed.values())))}"
    try:
        subprocess.Popen(["open", "-a", target])
        return f"Launched application: {target}"
    except Exception as exc:
        return f"Failed to launch {target}: {exc}"


def list_pending_tasks(db_path: str = "intelligence.db") -> str:
    """Read pending tasks from SQLite database."""
    path = Path(db_path)
    if not path.exists():
        return "No task database found yet."
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute(
            "SELECT id, title, priority, category FROM tasks WHERE status != 'Done' ORDER BY id DESC LIMIT 10"
        ).fetchall()
        if not rows:
            return "Zero pending tasks in queue."
        return "\n".join(f"[{r[0]}] {r[1]} ({r[2]} | {r[3]})" for r in rows)
    except Exception as exc:
        return f"Task read error: {exc}"
    finally:
        conn.close()


def run_ultron_agent(
    user_goal: str,
    add_task_fn: Callable[..., Any],
    rag_query_fn: Callable[[str], str],
    model: str = "llama3.2",
) -> dict:
    """
    Autonomous ReAct-style local agent loop using Ollama.
    Decides whether to call local tools or answer directly.
    """
    system_prompt = (
        "You are U.L.T.R.O.N., an autonomous local-first AI agent running on macOS. "
        "You can execute local tools by replying ONLY with valid JSON in this exact schema:\n"
        '{"tool": "<tool_name>", "arg": "<string_argument>", "thought": "<short reason>"}\n'
        "Available tools:\n"
        "1. add_task -> arg is task title (creates a High priority task in user database)\n"
        "2. breakdown_goal -> arg is semicolon-separated subtasks like 'Step 1; Step 2; Step 3'\n"
        "3. list_tasks -> arg is '' (lists current pending tasks)\n"
        "4. search_notes -> arg is search query (searches user local study_docs via Hybrid RAG)\n"
        "5. system_vitals -> arg is '' (checks Mac disk, OS, uptime)\n"
        "6. open_app -> arg is app name (Safari, Notes, Calculator, Finder, Terminal, Visual Studio Code)\n"
        "7. final_answer -> arg is your direct, concise response when no tool is needed.\n"
        "Respond ONLY with JSON."
    )

    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_goal},
        ],
    }

    try:
        req = urllib.request.Request(
            OLLAMA_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        content = raw.get("message", {}).get("content", "{}")
        decision = json.loads(content)
    except Exception as exc:
        # Deterministic fallback if Ollama is offline
        low = user_goal.lower()
        if "vital" in low or "battery" in low or "storage" in low or "system" in low:
            return {
                "thought": "Fallback local telemetry check (Ollama offline).",
                "tool": "system_vitals",
                "output": get_system_vitals(),
            }
        if "open " in low:
            app = user_goal.split("open ", 1)[1].strip()
            return {
                "thought": "Fallback app launcher.",
                "tool": "open_app",
                "output": open_local_app(app),
            }
        return {
            "thought": f"Ollama unreachable ({exc}). Start with `ollama serve`.",
            "tool": "offline",
            "output": "Local LLM offline. Run `ollama serve` in terminal to activate full autonomous reasoning.",
        }

    tool = str(decision.get("tool", "final_answer")).strip()
    arg = str(decision.get("arg", "")).strip()
    thought = str(decision.get("thought", "Executing directive.")).strip()

    if tool == "add_task" and arg:
        add_task_fn(arg, "Created autonomously by U.L.T.R.O.N.", "High", None, "Ultron", "ultron, auto")
        output = f"Autonomous directive logged to task matrix: '{arg}'"
    elif tool == "breakdown_goal" and arg:
        steps = [s.strip() for s in arg.split(";") if s.strip()]
        for idx, step in enumerate(steps, 1):
            add_task_fn(f"[U-{idx}] {step}", f"Sub-directive of: {user_goal}", "High", None, "Ultron", "ultron, plan")
        output = f"Decomposed goal into {len(steps)} autonomous sub-tasks:\n" + "\n".join(f"• {s}" for s in steps)
    elif tool == "list_tasks":
        output = list_pending_tasks()
    elif tool == "search_notes" and arg:
        output = rag_query_fn(arg)
    elif tool == "system_vitals":
        output = get_system_vitals()
    elif tool == "open_app" and arg:
        output = open_local_app(arg)
    else:
        tool = "final_answer"
        output = arg or "Directive acknowledged."

    return {"thought": thought, "tool": tool, "output": output}
