# J.A.R.V.I.S. Mark III — Local-First Personal Intelligence & Hybrid RAG System

A modular, local-first AI productivity cockpit and study copilot built with **Python, Streamlit, SQLite, Ollama (Llama 3.2), and Offline Whisper**. Designed to run 100% locally on Apple Silicon with zero cloud dependency.

## Key Features
- **Command Center & Task Engine:** SQLite-backed task manager with priority levels, deadlines, tags, focus session tracking, and daily study streaks.
- **Hybrid Vector + Lexical RAG Lab (`rag_engine.py`):** Indexes local `.md`, `.txt`, `.py`, `.c`, and `.cpp` study notes/codebases, blends Ollama embeddings (`nomic-embed-text`) with token overlap scoring, and returns inline **source citations, chunk IDs, and relevance percentages**.
- **Offline Voice Command Mode (`voice_engine.py`):** Uses `faster-whisper` (`int8` CPU inference) to transcribe spoken commands directly in the sidebar—supporting hands-free task creation (`"Add task..."`) and study queries (`"Ask..."`).

## Quickstart (macOS / Linux)
1. Clone the repo and create a virtual environment:
   `git clone https://github.com/anasrawat123/jarvis-mark-iii-rag.git && cd jarvis-mark-iii-rag`
2. Install dependencies:
   `python3 -m venv .venv && source .venv/bin/activate && pip install streamlit faster-whisper`
3. Start Ollama (`ollama pull llama3.2`) and run:
   `streamlit run app.py`
