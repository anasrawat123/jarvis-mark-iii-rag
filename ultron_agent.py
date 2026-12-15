import json
import platform
import shutil
import sqlite3
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable


OLLAMA_URL = "http://127.0.0.1:11434/api/chat"


def _init_memory_db(db_path: str = "intelligence.db") -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ultron_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                goal TEXT NOT NULL,
                trace_json TEXT NOT NULL,
                final_answer TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def save_agent_memory(goal: str, trace: list[dict], final_answer: str, db_path: str = "intelligence.db") -> None:
    _init_memory_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO ultron_memory (goal, trace_json, final_answer) VALUES (?, ?, ?)",
            (goal, json.dumps(trace), final_answer),
        )
        conn.commit()
    finally:
        conn.close()


def get_recent_memory(limit: int = 3, db_path: str = "intelligence.db") -> str:
    _init_memory_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT goal, final_answer FROM ultron_memory ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        if not rows:
            return "No prior agent memory."
        return "\n".join(f"- Goal: {r[0]} -> Outcome: {r[1][:140]}" for r in rows)
    finally:
        conn.close()


def get_system_vitals() -> str:
    """Return real-time local machine vitals (disk, OS, uptime)."""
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
    target = allowed.get(app_name.strip().lower())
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


def web_research(query: str) -> str:
    """Keyless web lookup via DuckDuckGo Instant Answer API."""
    try:
        encoded = urllib.parse.quote_plus(query)
        url = f"https://api.duckduckgo.com/?q={encoded}&format=json&no_html=1&skip_disambig=1"
        req = urllib.request.Request(url, headers={"User-Agent": "UltronMarkII/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        abstract = data.get("AbstractText", "").strip()
        related = [
            item.get("Text", "").strip()
            for item in data.get("RelatedTopics", [])
            if isinstance(item, dict) and item.get("Text")
        ][:3]
        if abstract:
            return abstract
        if related:
            return " | ".join(related)
        return f"No instant summary found for '{query}'."
    except Exception as exc:
        return f"Web research error: {exc}"


def save_note_to_docs(payload: str, docs_dir: str = "study_docs") -> str:
    """Save a markdown note into study_docs/ using 'filename.md :: content' format."""
    folder = Path(docs_dir)
    folder.mkdir(parents=True, exist_ok=True)
    if "::" in payload:
        raw_name, content = payload.split("::", 1)
    else:
        raw_name, content = "ultron_note.md", payload
    safe_name = "".join(c for c in raw_name.strip() if c.isalnum() or c in ("_", "-", ".")) or "ultron_note.md"
    if not safe_name.endswith((".md", ".txt")):
        safe_name += ".md"
    target = folder / safe_name
    target.write_text(content.strip() + "\n", encoding="utf-8")
    return f"Saved note to {target}"



def place_urgent_call(target_and_reason: str, contacts_file: str = "contacts.json") -> str:
    """
    Autonomous urgent call tool.
    Input format: 'contact_key_or_number :: urgent message'
    Uses Twilio AI Voice if credentials exist in env, otherwise falls back to macOS tel:// / facetime-audio://.
    """
    import os
    if "::" in target_and_reason:
        raw_target, reason = [x.strip() for x in target_and_reason.split("::", 1)]
    else:
        raw_target, reason = target_and_reason.strip(), "Urgent directive triggered by U.L.T.R.O.N."

    phone = raw_target
    display_name = raw_target
    c_path = Path(contacts_file)
    if c_path.exists():
        try:
            contacts = json.loads(c_path.read_text(encoding="utf-8"))
            match = contacts.get(raw_target.lower())
            if not match:
                for k, v in contacts.items():
                    if raw_target.lower() in v.get("name", "").lower():
                        match = v
                        break
            if match:
                phone = match["phone"]
                display_name = match["name"]
        except Exception:
            pass

    sid = os.environ.get("TWILIO_ACCOUNT_SID")
    token = os.environ.get("TWILIO_AUTH_TOKEN")
    from_num = os.environ.get("TWILIO_FROM_NUMBER")

    if sid and token and from_num:
        try:
            from twilio.rest import Client
            client = Client(sid, token)
            twiml_msg = f"<Response><Say voice='alice'>Urgent alert from Ultron. {reason}</Say></Response>"
            call = client.calls.create(to=phone, from_=from_num, twiml=twiml_msg, time_limit=60)
            return f"Automated Twilio AI voice call placed to {display_name} ({phone}) | SID: {call.sid} | Reason: {reason}"
        except Exception as exc:
            return f"Twilio call failed ({exc}); check credentials."

    # Free local macOS continuity / FaceTime audio fallback
    try:
        subprocess.Popen(["open", f"facetime-audio://{phone}"])
        return f"Initiated local macOS audio call to {display_name} ({phone}) | Reason: {reason}"
    except Exception as exc:
        return f"Local call trigger failed: {exc}"


def run_ultron_agent(
    user_goal: str,
    add_task_fn: Callable[..., Any],
    rag_query_fn: Callable[[str], str],
    model: str = "llama3.2",
    max_steps: int = 3,
) -> dict:
    """
    Multi-step ReAct autonomous agent loop (up to 3 sequential tool calls)
    with persistent SQLite memory and execution trace.
    """
    memory_context = get_recent_memory(limit=3)
    system_prompt = (
        "You are U.L.T.R.O.N. Mark II, a multi-step autonomous local AI agent on macOS. "
        "You can chain up to 3 tool calls to fulfill a goal. Reply ONLY with valid JSON:\n"
        '{"tool": "<tool_name>", "arg": "<string_argument>", "thought": "<short reasoning>"}\n'
        "Available tools:\n"
        "1. search_notes -> arg is query (searches local study_docs via Hybrid RAG)\n"
        "2. web_research -> arg is topic (fetches live web summary)\n"
        "3. save_note -> arg is 'filename.md :: markdown content' (saves into study_docs)\n"
        "4. add_task -> arg is task title (logs High priority task)\n"
        "5. breakdown_goal -> arg is 'Step 1; Step 2; Step 3' (creates multiple sub-tasks)\n"
        "6. list_tasks -> arg is '' (reads current pending tasks)\n"
        "7. system_vitals -> arg is '' (checks Mac disk, OS, uptime)\n"
        "8. open_app -> arg is app name (Safari, Notes, Calculator, Finder, Terminal, Visual Studio Code)\n"
        "9. final_answer -> arg is your final synthesized response once all needed tools have run.\n"
        f"Recent Memory:\n{memory_context}\n"
        "Respond ONLY with JSON."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_goal},
    ]
    trace: list[dict] = []
    final_output = ""

    for step_idx in range(1, max_steps + 1):
        try:
            req = urllib.request.Request(
                OLLAMA_URL,
                data=json.dumps(
                    {"model": model, "stream": False, "format": "json", "messages": messages}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            decision = json.loads(raw.get("message", {}).get("content", "{}"))
        except Exception as exc:
            low = user_goal.lower()
            if "vital" in low or "storage" in low or "system" in low:
                obs = get_system_vitals()
                trace.append({"step": step_idx, "thought": "Fallback telemetry", "tool": "system_vitals", "observation": obs})
                final_output = obs
            elif "open " in low:
                app = user_goal.split("open ", 1)[1].strip()
                obs = open_local_app(app)
                trace.append({"step": step_idx, "thought": "Fallback app launch", "tool": "open_app", "observation": obs})
                final_output = obs
            else:
                final_output = f"Ollama offline ({exc}). Start `ollama serve` for multi-step reasoning."
                trace.append({"step": step_idx, "thought": "LLM connection failed", "tool": "offline", "observation": final_output})
            break

        tool = str(decision.get("tool", "final_answer")).strip()
        arg = str(decision.get("arg", "")).strip()
        thought = str(decision.get("thought", f"Step {step_idx} reasoning.")).strip()

        if tool == "final_answer" or step_idx == max_steps and tool not in (
            "add_task", "breakdown_goal", "save_note", "open_app"
        ):
            final_output = arg or (trace[-1]["observation"] if trace else "Directive completed.")
            trace.append({"step": step_idx, "thought": thought, "tool": "final_answer", "observation": final_output})
            break

        if tool == "add_task" and arg:
            add_task_fn(arg, "Created autonomously by U.L.T.R.O.N. Mark II", "High", None, "Ultron", "ultron, auto")
            obs = f"Logged task: '{arg}'"
        elif tool == "breakdown_goal" and arg:
            steps = [s.strip() for s in arg.split(";") if s.strip()]
            for i, s in enumerate(steps, 1):
                add_task_fn(f"[U-{i}] {s}", f"Sub-directive of: {user_goal}", "High", None, "Ultron", "ultron, plan")
            obs = f"Created {len(steps)} sub-tasks: " + "; ".join(steps)
        elif tool == "list_tasks":
            obs = list_pending_tasks()
        elif tool == "search_notes" and arg:
            obs = rag_query_fn(arg)
        elif tool == "web_research" and arg:
            obs = web_research(arg)
        elif tool == "save_note" and arg:
            obs = save_note_to_docs(arg)
        elif tool == "system_vitals":
            obs = get_system_vitals()
        elif tool == "open_app" and arg:
            obs = open_local_app(arg)
        else:
            final_output = arg or "Directive acknowledged."
            trace.append({"step": step_idx, "thought": thought, "tool": "final_answer", "observation": final_output})
            break

        trace.append({"step": step_idx, "thought": thought, "tool": tool, "observation": obs})
        messages.append({"role": "assistant", "content": json.dumps(decision)})
        messages.append(
            {
                "role": "user",
                "content": f"Tool `{tool}` output:\n{obs}\nDecide next tool or return `final_answer`.",
            }
        )

    if not final_output and trace:
        final_output = trace[-1]["observation"]

    save_agent_memory(user_goal, trace, final_output)
    last_tool = trace[-1]["tool"] if trace else "final_answer"
    last_thought = trace[-1]["thought"] if trace else "Executed directive."
    return {
        "thought": last_thought,
        "tool": last_tool,
        "output": final_output,
        "trace": trace,
    }
