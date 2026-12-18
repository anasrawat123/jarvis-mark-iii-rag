
import sqlite3
from pathlib import Path
from datetime import date, datetime

import streamlit as st
from ultron_agent import run_ultron_agent
from voice_engine import transcribe_audio_bytes, parse_voice_intent, speak_jarvis
import csv, io
from rag_engine import load_documents_from_folder, answer_with_citations
from log_parser import parse_entry

# ---------------- CONFIGURATION ----------------

st.set_page_config(
    page_title="NEXUS | Personal Intelligence",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded"
)

DB_PATH = Path(__file__).parent / "tasks.db"
PRIORITIES = ["Low", "Medium", "High", "Critical"]
DEFAULT_CATEGORIES = ["General", "Learning", "Work", "Health", "Personal"]


# ---------------- DATABASE ----------------

def get_connection():
    return sqlite3.connect(DB_PATH)


def create_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                priority TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                created_date TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                deadline TEXT
            )
        """)

        # Upgrade an older database without deleting existing tasks.
        columns = {
            row[1] for row in
            conn.execute("PRAGMA table_info(tasks)").fetchall()
        }

        if "description" not in columns:
            conn.execute("""
                ALTER TABLE tasks
                ADD COLUMN description TEXT NOT NULL DEFAULT ''
            """)

        if "deadline" not in columns:
            conn.execute("""
                ALTER TABLE tasks
                ADD COLUMN deadline TEXT
            """)

        if "category" not in columns:
            conn.execute("""
                ALTER TABLE tasks
                ADD COLUMN category TEXT NOT NULL DEFAULT 'General'
            """)

        if "tags" not in columns:
            conn.execute("""
                ALTER TABLE tasks
                ADD COLUMN tags TEXT NOT NULL DEFAULT ''
            """)


def add_task(name, description, priority, deadline, category, tags):
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO tasks
            (name, description, priority, deadline, category, tags,
             completed, created_date)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
        """, (
            name,
            description,
            priority,
            deadline,
            category,
            tags,
            date.today().isoformat()
        ))


def get_tasks():
    with get_connection() as conn:
        return conn.execute("""
            SELECT id, name, description, priority,
                   deadline, completed, created_date, category, tags
            FROM tasks
            ORDER BY completed ASC, id DESC
        """).fetchall()


def update_task_status(task_id, completed):
    with get_connection() as conn:
        conn.execute(
            "UPDATE tasks SET completed = ? WHERE id = ?",
            (int(completed), task_id)
        )


def delete_task(task_id):
    with get_connection() as conn:
        conn.execute(
            "DELETE FROM tasks WHERE id = ?",
            (task_id,)
        )


st.markdown("""
<style>
.stApp {background: radial-gradient(circle at 8% 0%, #25235e 0%, transparent 31rem), radial-gradient(circle at 92% 10%, #0a554d 0%, transparent 25rem), #090b14; color: #edf0ff;}
[data-testid="stSidebar"] {background: linear-gradient(180deg, #11142a, #090b14); border-right: 1px solid rgba(133,146,255,.18);}
.block-container {max-width: 1380px; padding-top: 2.6rem;}
h1,h2,h3 {color:#f7f8ff !important; letter-spacing:-.03em;}
div[data-testid="stVerticalBlockBorderWrapper"] {background:rgba(19,24,47,.72); border:1px solid rgba(142,151,255,.22) !important; border-radius:18px;}
div[data-testid="stVerticalBlockBorderWrapper"]:hover {border-color:rgba(112,244,208,.55) !important;}
.stButton > button {border-radius:10px; font-weight:650;}
.stButton > button[kind="primary"] {background:linear-gradient(90deg,#5e63ff,#48caaa); border:0;}
.stTextInput input,.stTextArea textarea,.stSelectbox [data-baseweb="select"] > div {background:rgba(10,13,28,.75) !important; border-color:rgba(150,158,255,.28) !important; color:#f5f6ff !important;}
.hero-kicker {color:#8e98ff;font-size:.78rem;font-weight:700;letter-spacing:.14em;}.hero-title {font-size:clamp(2.3rem,5vw,4rem);font-weight:800;line-height:.95;margin:.35rem 0 .8rem;}.hero-title span{color:#79f1d0;}.hero-copy{color:#b4bcdb;font-size:1.05rem;}
</style>
""", unsafe_allow_html=True)


# ---------------- NEXUS PRODUCTIVITY COCKPIT ----------------

def setup_focus_database():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS focus_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_date TEXT NOT NULL,
                minutes INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT ''
            )
        """)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(focus_sessions)")}
        if "subject" not in columns:
            conn.execute("ALTER TABLE focus_sessions ADD COLUMN subject TEXT NOT NULL DEFAULT 'General'")
        if "energy" not in columns:
            conn.execute("ALTER TABLE focus_sessions ADD COLUMN energy INTEGER")
        if "blocker" not in columns:
            conn.execute("ALTER TABLE focus_sessions ADD COLUMN blocker TEXT")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS study_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL
            )
        """)
        conn.execute("""
            INSERT OR IGNORE INTO study_settings (setting_key, setting_value)
            VALUES ('daily_goal_minutes', '120')
        """)


def log_focus(minutes, note, subject="General", energy=None, blocker=None):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO focus_sessions (session_date, minutes, note, subject, energy, blocker) VALUES (?, ?, ?, ?, ?, ?)",
            (date.today().isoformat(), minutes, note.strip(), subject, energy, blocker)
        )


def focus_minutes_today():
    with get_connection() as conn:
        return conn.execute(
            "SELECT COALESCE(SUM(minutes), 0) FROM focus_sessions WHERE session_date = ?",
            (date.today().isoformat(),)
        ).fetchone()[0]


def get_daily_goal():
    with get_connection() as conn:
        return int(conn.execute(
            "SELECT setting_value FROM study_settings WHERE setting_key = 'daily_goal_minutes'"
        ).fetchone()[0])


def save_daily_goal(minutes):
    with get_connection() as conn:
        conn.execute(
            "UPDATE study_settings SET setting_value = ? WHERE setting_key = 'daily_goal_minutes'",
            (str(minutes),)
        )


def study_streak():
    with get_connection() as conn:
        dates = {row[0] for row in conn.execute(
            "SELECT DISTINCT session_date FROM focus_sessions"
        ).fetchall()}
    streak = 0
    cursor = date.today()
    while cursor.isoformat() in dates:
        streak += 1
        cursor -= __import__('datetime').timedelta(days=1)
    return streak


def render_nexus():
    create_table()
    setup_focus_database()
    tasks = get_tasks()
    today = date.today()
    total = len(tasks)
    completed = sum(bool(task[5]) for task in tasks)
    pending = total - completed
    overdue = sum(1 for task in tasks if not task[5] and task[4] and date.fromisoformat(task[4]) < today)
    due_today = sum(1 for task in tasks if not task[5] and task[4] == today.isoformat())
    focus_minutes = focus_minutes_today()
    daily_goal = get_daily_goal()
    streak = study_streak()
    progress = completed / total if total else 0
    categories = sorted(set(DEFAULT_CATEGORIES) | {task[7] for task in tasks})

    st.markdown("""
    <style>
    .stApp {background: radial-gradient(circle at 8% 8%,#132c68 0,transparent 30rem),radial-gradient(circle at 95% 15%,#073a53 0,transparent 26rem),#070a13;color:#edf3ff;}
    [data-testid="stSidebar"]{background:#080c18;border-right:1px solid #1d3159}.block-container{max-width:1450px;padding:1.5rem 2.5rem 3rem}h1,h2,h3{color:#f6f8ff!important}.stMetric{background:#101827;border:1px solid #1b3158;border-radius:14px;padding:1rem}.stMetric label{color:#91a1c7!important}.stMetric [data-testid="stMetricValue"]{color:#eff6ff}.stButton>button{border-radius:9px;font-weight:700}.stButton>button[kind="primary"]{background:linear-gradient(90deg,#163eea,#16a4e7);border:0}.stTextInput input,.stTextArea textarea,.stSelectbox [data-baseweb="select"]>div{background:#0b1221!important;border-color:#243c6b!important;color:#eef4ff!important}.nexus-logo{font-size:1.65rem;font-weight:800}.nexus-logo span{color:#4ea6ff}.eyebrow{color:#6698ff;font-weight:700;font-size:.75rem;letter-spacing:.14em}.heading{font-size:2rem;font-weight:780;margin:.15rem 0}.sub{color:#8fa1c5}.panel{background:linear-gradient(145deg,rgba(15,24,42,.95),rgba(9,14,27,.95));border:1px solid #1b3158;border-radius:16px;padding:1rem 1.15rem}.blue{color:#5ca9ff}.task-row{padding:.72rem 0;border-bottom:1px solid #152746}.task-row:last-child{border:0}.pill{display:inline-block;border-radius:999px;background:#102b62;color:#7eb9ff;padding:.18rem .5rem;font-size:.72rem;font-weight:700;margin-right:.3rem}.danger{color:#ff7e97}.ok{color:#54dfb1}</style>
    """, unsafe_allow_html=True)

    st.markdown("#### ⚡ U.L.T.R.O.N. Autonomous Command Directive")
    u_col1, u_col2 = st.columns([4, 1])
    with u_col1:
        ultron_prompt = st.text_input(
            "Give Ultron a goal or command",
            placeholder="e.g. Break down my DSA exam prep into 4 tasks | Check system vitals | Open Calculator | Search my notes for pointers",
            label_visibility="collapsed",
            key="ultron_directive_input",
        )
    with u_col2:
        exec_ultron = st.button("Execute ⚡", use_container_width=True, type="primary")

    if exec_ultron and ultron_prompt.strip():
        def _rag_bridge(q: str) -> str:
            try:
                docs_dir = Path(__file__).parent / "study_docs"
                chunks = st.session_state.get("rag_chunks") or load_documents_from_folder(docs_dir)
                res = answer_with_citations(q, chunks)
                return res.get("answer", str(res))
            except Exception as e:
                return f"RAG lookup fallback: {e}"

        with st.spinner("U.L.T.R.O.N. reasoning & selecting tool..."):
            u_res = run_ultron_agent(ultron_prompt.strip(), add_task, _rag_bridge)
        st.session_state["ultron_last_result"] = u_res

    if "ultron_last_result" in st.session_state:
        u_last = st.session_state["ultron_last_result"]
        st.success(u_last["output"])
        v_col1, v_col2 = st.columns([1, 4])
        with v_col1:
            if st.button("🔊 Speak Response", key="ultron_tts_btn", use_container_width=True):
                speak_jarvis(u_last["output"])
        with st.expander("🧠 Multi-Step Execution Trace & Memory", expanded=True):
            for tr in u_last.get("trace", []):
                st.markdown(f"**Step {tr['step']} · `{tr['tool']}`** — _{tr['thought']}_")
                st.caption(tr["observation"])

    with st.expander("📥 Quick Ingest Files into Knowledge Base (`study_docs/`)", expanded=False):
        uploaded_files = st.file_uploader(
            "Drop .md, .txt, .py, .c, .cpp, or .pdf files to feed Ultron's Hybrid RAG",
            type=["md", "txt", "py", "c", "cpp", "pdf"],
            accept_multiple_files=True,
            key="ultron_doc_uploader",
        )
        if uploaded_files and st.button("Save & Index Files ⚡", key="ultron_save_docs_btn"):
            docs_dir = Path("study_docs")
            docs_dir.mkdir(parents=True, exist_ok=True)
            saved_names = []
            for uf in uploaded_files:
                dest = docs_dir / uf.name
                if uf.name.lower().endswith(".pdf"):
                    try:
                        import pypdf
                        reader = pypdf.PdfReader(uf)
                        extracted = "\n\n".join(page.extract_text() or "" for page in reader.pages)
                        dest = docs_dir / f"{Path(uf.name).stem}.txt"
                        dest.write_text(extracted, encoding="utf-8")
                    except Exception:
                        dest.write_bytes(uf.getvalue())
                else:
                    dest.write_bytes(uf.getvalue())
                saved_names.append(dest.name)
            st.success(f"Ingested {len(saved_names)} file(s): {', '.join(saved_names)}")


    st.markdown("""
    <style>
    .panel {background:linear-gradient(145deg,rgba(26,42,77,.94),rgba(7,12,28,.96))!important;border-color:rgba(91,159,255,.44)!important;box-shadow:16px 20px 38px rgba(0,0,0,.36),inset 1px 1px rgba(255,255,255,.07)!important;transform:perspective(900px) rotateX(1deg);transition:transform .22s ease,border-color .22s ease}
    .panel:hover {transform:perspective(900px) rotateX(0deg) translateY(-4px);border-color:#65c8ff!important}
    .panel b {letter-spacing:.02em}.stProgress > div > div > div > div {background:linear-gradient(90deg,#1f4fff,#56dcff)!important;box-shadow:0 0 14px #278eff}
    </style>
    """, unsafe_allow_html=True)

    with st.sidebar:
        st.markdown('<div class="nexus-logo">Fino<span>va</span></div>', unsafe_allow_html=True)
        st.caption("PERSONAL INTELLIGENCE SYSTEM")
        st.divider()
        view = st.radio("Navigate", ["⌘ Command Center", "✓ Tasks", "◉ Focus", "📚 RAG Lab", "▥ Analytics"], label_visibility="collapsed")
        st.divider()
        st.caption("VOICE COMMAND (OFFLINE WHISPER)")
        audio_clip = st.audio_input("Speak a command", label_visibility="collapsed")
        if audio_clip is not None:
            audio_bytes = audio_clip.getvalue()
            if st.session_state.get("last_audio_len") != len(audio_bytes):
                st.session_state["last_audio_len"] = len(audio_bytes)
                with st.spinner("Transcribing voice..."):
                    text, err = transcribe_audio_bytes(audio_bytes)
                if err:
                    st.error(err)
                elif text:
                    st.info(f"Heard: {text}")
                    intent = parse_voice_intent(text)
                    if intent["action"] == "add_task":
                        add_task(intent["title"], "Added via Voice Command", intent["priority"], None, "General", "voice")
                        st.toast(f"Voice task added: {intent['title']}", icon="🎙️")
                        st.rerun()
                    else:
                        st.session_state["voice_rag_question"] = intent["question"]
                        def _voice_rag_bridge(q: str) -> str:
                            try:
                                docs_dir = Path(__file__).parent / "study_docs"
                                chunks = st.session_state.get("rag_chunks") or load_documents_from_folder(docs_dir)
                                return answer_with_citations(q, chunks).get("answer", "")
                            except Exception as e:
                                return str(e)
                        v_res = run_ultron_agent(text, add_task, _voice_rag_bridge)
                        st.session_state["ultron_last_result"] = v_res
                        speak_jarvis(v_res["output"])
                        st.toast("U.L.T.R.O.N. executed voice directive!", icon="⚡")
        st.divider()
        st.caption("SYSTEM STATUS")
        st.success("Local database online")
        st.caption("Your data stays on this computer.")

    st.markdown("""
    <style>
    .stApp {
        background:
            radial-gradient(circle at 10% 10%, rgba(16, 185, 255, 0.16), transparent 34rem),
            radial-gradient(circle at 90% 12%, rgba(0, 245, 212, 0.13), transparent 30rem),
            radial-gradient(circle at 50% 100%, rgba(79, 70, 229, 0.14), transparent 38rem),
            #050811 !important;
        color: #eef6ff !important;
    }
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #070c1a 0%, #050811 100%) !important;
        border-right: 1px solid rgba(255, 77, 109, 0.25) !important;
    }
    .hud-banner {
        background: linear-gradient(135deg, rgba(10, 22, 46, 0.92), rgba(7, 13, 28, 0.95));
        border: 1px solid rgba(255, 77, 109, 0.35);
        box-shadow: 0 0 28px rgba(225, 29, 72, 0.14), inset 0 1px 0 rgba(255, 255, 255, 0.08);
        border-radius: 18px;
        padding: 1.15rem 1.4rem;
        margin-bottom: 1.1rem;
    }
    .hud-tag {
        display: inline-block;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 0.72rem;
        letter-spacing: 0.14em;
        color: #ff4d6d;
        background: rgba(225, 29, 72, 0.12);
        border: 1px solid rgba(255, 77, 109, 0.3);
        padding: 0.2rem 0.6rem;
        border-radius: 999px;
        margin-bottom: 0.45rem;
    }
    .panel {
        background: linear-gradient(145deg, rgba(13, 25, 49, 0.92), rgba(6, 11, 24, 0.96)) !important;
        border: 1px solid rgba(255, 77, 109, 0.32) !important;
        box-shadow: 0 12px 30px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(125, 211, 252, 0.12) !important;
        border-radius: 16px !important;
    }
    .panel:hover {
        border-color: #ff2a55 !important;
        box-shadow: 0 14px 34px rgba(255, 42, 85, 0.16) !important;
    }
    

    @keyframes hudRise {
        from {
            opacity: 0;
            transform: translateY(10px);
        }
        to {
            opacity: 1;
            transform: translateY(0);
        }
    }
    @keyframes hudGlow {
        0%, 100% {
            box-shadow: 0 0 22px rgba(225, 29, 72, 0.14), inset 0 1px 0 rgba(255, 255, 255, 0.08);
        }
        50% {
            box-shadow: 0 0 34px rgba(255, 42, 85, 0.25), inset 0 1px 0 rgba(125, 211, 252, 0.16);
        }
    }
    .hud-banner {
        animation: hudRise 0.45s ease-out both, hudGlow 4.5s ease-in-out infinite;
    }
    .panel, [data-testid="stMetric"] {
        animation: hudRise 0.5s ease-out both;
        transition: transform 0.22s ease, border-color 0.22s ease, box-shadow 0.22s ease;
    }
    .panel:hover {
        transform: translateY(-2px);
    }
    @media (prefers-reduced-motion: reduce) {
        .hud-banner, .panel, [data-testid="stMetric"] {
            animation: none !important;
            transition: none !important;
        }
    }
    
</style>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="hud-banner">
      <div class="hud-tag">J.A.R.V.I.S. · LOCAL NEURAL HUD</div>
      <div class="heading">Welcome back, <span class="blue">Builder</span></div>
      <div class="sub">Convert your intentions into focused, measurable progress — 100% offline &amp; free.</div>
    </div>
    """, unsafe_allow_html=True)
    st.markdown("<br>", unsafe_allow_html=True)

    with st.expander("＋ Quick capture a task", expanded=False):
        with st.form("nexus_quick_add", clear_on_submit=True):
            name = st.text_input("What needs to happen?", placeholder="e.g. Finish portfolio dashboard")
            a, b, c, d = st.columns(4)
            with a: priority = st.selectbox("Priority", PRIORITIES, index=1, key="n_priority")
            with b: category = st.selectbox("Category", categories, key="n_category")
            with c: tags = st.text_input("Tags", placeholder="portfolio, python", key="n_tags")
            with d: has_due = st.checkbox("Set deadline", key="n_due_check")
            due = st.date_input("Deadline", value=today, key="n_due") if has_due else None
            if st.form_submit_button("Add to command center", type="primary", use_container_width=True):
                if name.strip():
                    add_task(name.strip(), "", priority, due.isoformat() if due else None, category, tags.strip())
                    st.toast("Task captured.", icon="⚡")
                    st.rerun()
                st.error("Give the task a name first.")

    if view == "⌘ Command Center":
        left, middle, right = st.columns([1, 1, 1])
        with left:
            st.markdown('<div class="panel"><b>Today’s Focus</b><br><br><span class="sub">Focused work logged today</span><h2>' + str(focus_minutes) + ' / ' + str(daily_goal) + ' min</h2></div>', unsafe_allow_html=True)
            if st.button("Start 25-minute focus", type="primary", use_container_width=True):
                st.session_state["focus_prompt"] = True
        with middle:
            score = max(0, min(100, round(progress * 70 + min(focus_minutes, 120) / 4 - overdue * 8)))
            st.markdown(f'<div class="panel"><b>Productivity Score</b><br><br><h2 class="blue">{score}/100</h2><span class="sub">Completion + focus + deadline health</span></div>', unsafe_allow_html=True)
        with right:
            st.markdown(f'<div class="panel"><b>Study Streak</b><br><br><h2>{streak} days</h2><span class="sub">{completed} completed · {pending} pending</span></div>', unsafe_allow_html=True)

        if st.session_state.get("focus_prompt"):
            with st.form("focus_log_form"):
                st.info("When your session ends, log it here to build a real focus history.")
                minutes = st.slider("Minutes focused", 5, 180, 25, step=5)
                subject = st.selectbox("Subject", ["Programming", "DSA", "Python", "SQL", "AI / ML", "College", "Other"], key="quick_subject")
                note = st.text_input("What did you work on?")
                if st.form_submit_button("Log focus session", type="primary"):
                    log_focus(minutes, note, subject)
                    st.session_state["focus_prompt"] = False
                    st.toast("Focus session recorded.", icon="🎯")
                    st.rerun()

        st.markdown("<br>", unsafe_allow_html=True)
        chart_col, completion_col = st.columns([2, 1])
        with chart_col:
            st.markdown('<div class="panel"><b>Weekly Activity</b><br><span class="sub">Tasks added during the last seven days</span>', unsafe_allow_html=True)
            daily = []
            for offset in range(6, -1, -1):
                current_day = today - __import__('datetime').timedelta(days=offset)
                daily.append({
                    "Day": current_day.strftime("%a"),
                    "Tasks captured": sum(task[6] == current_day.isoformat() for task in tasks)
                })
            st.line_chart(daily, x="Day", y="Tasks captured", height=220)
            st.markdown('</div>', unsafe_allow_html=True)
        with completion_col:
            st.markdown('<div class="panel"><b>Completion Ring</b><br><br>', unsafe_allow_html=True)
            st.progress(progress)
            st.markdown(f'<h1 class="blue">{progress:.0%}</h1><span class="sub">{completed} completed<br>{pending} remaining</span></div>', unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)
        upcoming_col, insight_col = st.columns([2, 1])
        with upcoming_col:
            st.subheader("Upcoming tasks")
            upcoming = sorted([task for task in tasks if not task[5]], key=lambda task: task[4] or "9999-12-31")[:5]
            if not upcoming: st.info("Your mission queue is clear.")
            for task in upcoming:
                due_text = task[4] or "No deadline"
                st.markdown(f'<div class="task-row"><b>{task[1]}</b><br><span class="pill">{task[3]}</span><span class="sub">{task[7]} · {due_text}</span></div>', unsafe_allow_html=True)
        with insight_col:
            st.subheader("AI Insights")
            if overdue: st.warning(f"{overdue} task(s) are overdue. Clear one before adding new work.")
            elif due_today: st.info(f"{due_today} task(s) need attention today. Try one focused session.")
            elif pending: st.success("Your queue is healthy. Pick the highest-priority task and begin.")
            else: st.success("Everything is complete. Plan your next meaningful mission.")

    elif view == "✓ Tasks":
        st.subheader("Mission board")
        f1, f2, f3 = st.columns(3)
        with f1: query = st.text_input("Search", placeholder="Search tasks, tags or categories")
        with f2: status = st.selectbox("Status", ["All", "Open", "Completed"])
        with f3: chosen_category = st.selectbox("Category", ["All"] + categories)
        displayed = []
        for task in tasks:
            matches = query.lower() in f"{task[1]} {task[2]} {task[7]} {task[8]}".lower()
            matches = matches and (status == "All" or (status == "Completed") == bool(task[5]))
            matches = matches and (chosen_category == "All" or task[7] == chosen_category)
            if matches: displayed.append(task)
        for task in displayed:
            with st.container(border=True):
                c1, c2 = st.columns([8, 1])
                with c1:
                    done = "✓" if task[5] else "○"
                    st.markdown(f"### {done} {task[1]}")
                    if task[2]: st.write(task[2])
                    st.caption(f"{task[3]} · {task[7]} · {task[8] or 'No tags'} · Due: {task[4] or 'No deadline'}")
                with c2:
                    new_value = st.checkbox("Done", value=bool(task[5]), key=f"nexus_done_{task[0]}")
                    if new_value != bool(task[5]):
                        update_task_status(task[0], new_value); st.rerun()
        if not displayed: st.info("No tasks match your filters.")

    elif view == "◉ Focus":
        st.subheader("Focus studio")
        st.markdown(f'<div class="panel"><h2>Deep-work studio</h2><p class="sub">Today: {focus_minutes} / {daily_goal} minutes · {streak}-day study streak</p></div>', unsafe_allow_html=True)
        goal_col, ring_col = st.columns([2, 1])
        with goal_col:
            with st.form("study_goal"):
                updated_goal = st.slider("Daily study goal (minutes)", 30, 600, daily_goal, step=15)
                if st.form_submit_button("Save daily goal"):
                    save_daily_goal(updated_goal)
                    st.toast("Daily study goal updated.", icon="⚙️")
                    st.rerun()
        with ring_col:
            st.progress(min(focus_minutes / daily_goal, 1))
            st.metric("Goal progress", f"{min(focus_minutes / daily_goal, 1):.0%}")
        with st.form("manual_focus"):
            minutes = st.number_input("Minutes", min_value=5, max_value=240, value=25, step=5)
            subject = st.selectbox("Subject", ["Programming", "DSA", "Python", "SQL", "AI / ML", "College", "Other"], key="manual_subject")
            note = st.text_input("Session note", placeholder="What did you make progress on?")
            if st.form_submit_button("Log completed session", type="primary"):
                log_focus(minutes, note, subject); st.toast("Focus session saved.", icon="🎯"); st.rerun()
        st.markdown("#### Quick Smart Log (auto-parsed)")
        with st.form("smart_focus_log", clear_on_submit=True):
            raw_log = st.text_input(
                "Write one natural sentence",
                placeholder="e.g. Studied DSA recursion 45m, stuck on base case, tired",
            )
            if st.form_submit_button("Parse & Log ⚡", type="primary"):
                if raw_log.strip():
                    parsed = parse_entry(raw_log.strip())
                    mins = parsed.duration_min or 25
                    log_focus(mins, parsed.raw_text, parsed.category.title(), parsed.energy, parsed.blocker)
                    st.toast(f"Saved {mins}m · {parsed.category} · energy={parsed.energy}", icon="🧠")
                    st.rerun()
                else:
                    st.warning("Type a quick update first.")
        st.metric("Focus logged today", f"{focus_minutes} min")

    elif view == "📚 RAG Lab":
        st.subheader("Hybrid RAG Lab (Citations + Source Filter)")
        docs_dir = Path(__file__).parent / "study_docs"
        docs_dir.mkdir(exist_ok=True)

        if "rag_chunks" not in st.session_state:
            st.session_state["rag_chunks"] = load_documents_from_folder(docs_dir)

        col_idx1, col_idx2 = st.columns([2, 1])
        with col_idx1:
            st.caption(f"Folder: `{docs_dir}` — isme `.md`, `.txt`, `.py`, `.c` files daalo")
        with col_idx2:
            if st.button("Re-index study_docs", use_container_width=True):
                st.session_state["rag_chunks"] = load_documents_from_folder(docs_dir)
                st.rerun()

        chunks = st.session_state["rag_chunks"]
        sources = sorted({c["source"] for c in chunks})
        selected_source = st.selectbox("Filter by source file", ["All"] + sources)

        question = st.text_input("Ask from your notes or code", placeholder="e.g. How do pointers work in C?")
        if st.button("Query with Citations", type="primary") and question.strip():
            result = answer_with_citations(
                question.strip(),
                chunks,
                selected_source=selected_source,
                llm_model="llama3.2",
            )
            st.markdown("### Answer")
            st.write(result["answer"])
            tts_col1, tts_col2 = st.columns([1, 3])
            with tts_col1:
                if st.button("🔊 Speak Answer", use_container_width=True):
                    ok, tts_err = speak_jarvis(result["answer"])
                    if ok:
                        st.toast("J.A.R.V.I.S. speaking...", icon="🔊")
                    elif tts_err:
                        st.warning(tts_err)

            if result["citations"]:
                st.markdown("### Sources & Chunk Inspector")
                for cite in result["citations"]:
                    with st.expander(f"{cite['source']} · Chunk #{cite['chunk_id']} · Relevance {cite['score']}%"):
                        st.write(cite["text"])

    else:
        st.subheader("Performance analytics")
        a, b, c = st.columns(3)
        a.metric("Completion rate", f"{progress:.0%}")
        b.metric("Focus today", f"{focus_minutes} min")
        c.metric("Deadline health", "Needs attention" if overdue else "On track")
        st.markdown("### Task distribution")
        distribution = {category: sum(task[7] == category for task in tasks) for category in categories}
        st.bar_chart(distribution)
        st.markdown("### Suggested next move")
        if overdue: st.error("Resolve an overdue high-priority task to restore a healthy queue.")
        elif pending: st.info("Schedule a 25-minute focus session for your highest-priority open task.")
        else: st.success("Your queue is empty—capture your next goal while it is fresh.")
        st.markdown("### Export Focus Logs (for future ML)")
        with get_connection() as conn:
            f_rows = conn.execute("SELECT id, session_date, minutes, subject, energy, blocker, note FROM focus_sessions ORDER BY id DESC").fetchall()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["id", "session_date", "minutes", "subject", "energy", "blocker", "note"])
        w.writerows(f_rows)
        st.download_button("Download focus_logs.csv", buf.getvalue(), "focus_logs.csv", "text/csv")

    st.divider()
    st.caption("FINOVA INSPIRED · NEXUS PERSONAL INTELLIGENCE · LOCAL-FIRST SQLITE")


# ---------------- INITIALIZE ----------------

render_nexus()
st.stop()

st.markdown("""
<div class="hero-kicker">PERSONAL OPERATING SYSTEM · ONLINE</div>
<div class="hero-title">Build focus.<br><span>Ship momentum.</span></div>
<div class="hero-copy">Your local-first command center for ideas, deadlines and daily execution.</div>
""", unsafe_allow_html=True)

st.divider()


# ---------------- ADD TASK ----------------

st.subheader("➕ Add New Task")

with st.form("task_form", clear_on_submit=True):

    task_name = st.text_input(
        "Task Name",
        placeholder="Example: Complete Python project"
    )

    description = st.text_area(
        "Description",
        placeholder="Write the details of your task..."
    )

    form_col1, form_col2, form_col3 = st.columns(3)
    with form_col1:
        priority = st.selectbox("Priority", PRIORITIES, index=1)
    with form_col2:
        category = st.selectbox("Category", DEFAULT_CATEGORIES)
    with form_col3:
        tags = st.text_input("Tags", placeholder="python, portfolio")

    has_deadline = st.checkbox("Set a deadline")

    deadline = None

    if has_deadline:
        deadline = st.date_input(
            "Select Deadline",
            value=date.today()
        )

    submitted = st.form_submit_button(
        "Add Task",
        use_container_width=True
    )

    if submitted:
        if not task_name.strip():
            st.error("Please enter a task name.")
        else:
            add_task(
                task_name.strip(),
                description.strip(),
                priority,
                deadline.isoformat() if deadline else None,
                category,
                tags.strip()
            )
            st.success("Task added successfully!")
            st.rerun()


st.divider()


# ---------------- TASK STATISTICS ----------------

tasks = get_tasks()

total = len(tasks)
completed = sum(1 for task in tasks if task[5] == 1)
pending = total - completed
overdue = sum(
    1 for task in tasks
    if not task[5] and task[4] and date.fromisoformat(task[4]) < date.today()
)
due_today = sum(
    1 for task in tasks
    if not task[5] and task[4] == date.today().isoformat()
)
progress = completed / total if total else 0

col1, col2, col3, col4, col5 = st.columns(5)

col1.metric("Total Tasks", total)
col2.metric("In Motion", pending)
col3.metric("Completed", completed, f"{progress:.0%} complete")
col4.metric("Due Today", due_today)
col5.metric("Overdue", overdue)

st.divider()


# ---------------- DISPLAY TASKS ----------------

st.subheader("📋 Your Tasks")

filter_col1, filter_col2, filter_col3, filter_col4 = st.columns([2, 1, 1, 1])

with filter_col1:
    search_query = st.text_input(
        "Search tasks",
        placeholder="Search by task name or description..."
    )

with filter_col2:
    status_filter = st.selectbox(
        "Status",
        ["All", "Pending", "Completed"]
    )

with filter_col3:
    priority_filter = st.selectbox(
        "Priority filter",
        ["All", "Critical", "High", "Medium", "Low"]
    )

with filter_col4:
    all_categories = sorted({task[7] for task in tasks} | set(DEFAULT_CATEGORIES))
    category_filter = st.selectbox("Category", ["All"] + all_categories)

filtered_tasks = []
for task in tasks:
    _, name, description, priority, _, is_completed, _, category, tags = task
    matches_search = search_query.lower() in (
        f"{name} {description} {category} {tags}".lower()
    )
    matches_status = (
        status_filter == "All"
        or (status_filter == "Completed" and is_completed)
        or (status_filter == "Pending" and not is_completed)
    )
    matches_priority = (
        priority_filter == "All" or priority == priority_filter
    )
    matches_category = category_filter == "All" or category == category_filter

    if matches_search and matches_status and matches_priority and matches_category:
        filtered_tasks.append(task)

if not tasks:
    st.info("No tasks available. Add your first task!")
elif not filtered_tasks:
    st.info("No tasks match your current filters.")
else:
    for task in filtered_tasks:
        (
            task_id,
            name,
            description,
            priority,
            deadline,
            is_completed,
            created_date,
            category,
            tags
        ) = task

        with st.container(border=True):
            col1, col2 = st.columns([5, 1])

            with col1:
                st.markdown(
                    f"**{'✅' if is_completed else '📌'} {name}**"
                )

                st.caption(
                    f"{priority} · {category} | Created: {created_date}"
                )

                if description:
                    st.write(description)

                if tags:
                    st.caption(f"Tags · {tags}")

                if deadline:
                    due_date = date.fromisoformat(deadline)

                    if not is_completed and due_date < date.today():
                        st.error(f"Overdue: {deadline}")
                    else:
                        st.caption(f"Deadline: {deadline}")
                else:
                    st.caption("No deadline set")

            with col2:
                new_status = st.checkbox(
                    "Completed",
                    value=bool(is_completed),
                    key=f"complete_{task_id}"
                )

                if new_status != bool(is_completed):
                    update_task_status(task_id, new_status)
                    st.rerun()

                if st.button(
                    "🗑️ Delete",
                    key=f"delete_{task_id}"
                ):
                    delete_task(task_id)
                    st.rerun()


st.divider()


# ---------------- PRODUCTIVITY ----------------

st.subheader("📈 Productivity Progress")

if total > 0:
    st.progress(progress)
    st.write(f"**{progress * 100:.1f}%** tasks completed. Keep your momentum alive.")
else:
    st.write("Your productivity statistics will appear here.")

st.caption(
    "Personal Intelligence Dashboard | Powered by Python, Streamlit and SQLite"
)

