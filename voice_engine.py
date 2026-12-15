import tempfile
from pathlib import Path
from typing import Tuple


def transcribe_audio_bytes(audio_bytes: bytes, model_size: str = "base") -> Tuple[str, str | None]:
    """Transcribe WAV audio bytes offline using faster-whisper on Apple Silicon."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return "", "faster-whisper installed nahi hai. Terminal mein `uv pip install faster-whisper` chalao."

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = Path(tmp.name)

        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(tmp_path), beam_size=1)
        transcript = " ".join(seg.text.strip() for seg in segments).strip()
        return transcript, None
    except Exception as exc:
        return "", f"Voice transcription error: {exc}"
    finally:
        if tmp_path and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def parse_voice_intent(transcript: str) -> dict:
    """Parse spoken command into either a task creation or a RAG query."""
    cleaned = transcript.strip()
    lower = cleaned.lower()

    for prefix in ("add task ", "create task ", "new task ", "remind me to "):
        if lower.startswith(prefix):
            task_body = cleaned[len(prefix) :].strip()
            priority = "Medium"
            for p in ("critical", "high", "low", "medium"):
                if f"{p} priority" in lower or f"!{p}" in lower:
                    priority = p.capitalize()
            return {"action": "add_task", "title": task_body, "priority": priority}

    for prefix in ("ask ", "search ", "explain ", "what is ", "how "):
        if lower.startswith(prefix):
            return {"action": "rag_query", "question": cleaned}

    return {"action": "add_task", "title": cleaned, "priority": "Medium"}
