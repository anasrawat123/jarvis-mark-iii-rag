import json
import math
import re
from pathlib import Path
from typing import Any
from urllib import error, request


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9_+#.-]{2,}", text.lower())


def chunk_text(text: str, chunk_size: int = 600, overlap: int = 100) -> list[str]:
    cleaned = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not cleaned:
        return []
    chunks: list[str] = []
    start = 0
    step = max(1, chunk_size - overlap)
    while start < len(cleaned):
        piece = cleaned[start : start + chunk_size].strip()
        if piece:
            chunks.append(piece)
        start += step
    return chunks


def load_documents_from_folder(folder: Path, allowed_exts: set[str] | None = None) -> list[dict[str, Any]]:
    if allowed_exts is None:
        allowed_exts = {".md", ".txt", ".py", ".c", ".cpp", ".h", ".json", ".csv"}
    docs: list[dict[str, Any]] = []
    if not folder.exists():
        return docs

    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        if any(part.startswith(".") or part in {"venv", ".venv", ".venv-1", ".venv-2", "__pycache__"} for part in path.parts):
            continue
        if path.suffix.lower() not in allowed_exts:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for idx, chunk in enumerate(chunk_text(content)):
            docs.append({
                "source": str(path.relative_to(folder)),
                "chunk_id": idx,
                "text": chunk,
            })
    return docs


def _lexical_score(query_tokens: list[str], chunk_text_str: str) -> float:
    if not query_tokens:
        return 0.0
    doc_tokens = _tokenize(chunk_text_str)
    if not doc_tokens:
        return 0.0
    doc_freq: dict[str, int] = {}
    for tok in doc_tokens:
        doc_freq[tok] = doc_freq.get(tok, 0) + 1

    q_set = set(query_tokens)
    matched = sum(min(doc_freq.get(tok, 0), 3) for tok in q_set)
    raw = matched / max(1, len(q_set))
    return min(1.0, raw / 2.0)


def _cosine_sim(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def _ollama_embed(text: str, model: str = "nomic-embed-text", base_url: str = "http://localhost:11434") -> list[float] | None:
    payload = json.dumps({"model": model, "prompt": text}).encode("utf-8")
    req = request.Request(
        f"{base_url.rstrip('/')}/api/embeddings",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            emb = data.get("embedding")
            if isinstance(emb, list) and emb:
                return [float(x) for x in emb]
    except (error.URLError, TimeoutError, ValueError, KeyError):
        return None
    return None


def _ollama_generate(prompt: str, model: str = "llama3.2", base_url: str = "http://localhost:11434") -> str | None:
    payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
    req = request.Request(
        f"{base_url.rstrip('/')}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            out = data.get("response", "").strip()
            return out or None
    except (error.URLError, TimeoutError, ValueError, KeyError):
        return None


def hybrid_retrieve(
    question: str,
    chunks: list[dict[str, Any]],
    selected_source: str = "All",
    top_k: int = 3,
    embed_model: str = "nomic-embed-text",
) -> list[dict[str, Any]]:
    pool = (
        chunks
        if selected_source == "All"
        else [c for c in chunks if c["source"] == selected_source]
    )
    if not pool:
        return []

    q_tokens = _tokenize(question)
    q_emb = _ollama_embed(question, model=embed_model) if q_tokens else None

    scored: list[dict[str, Any]] = []
    for item in pool:
        lex = _lexical_score(q_tokens, item["text"])
        vec_score = 0.0
        if q_emb is not None:
            c_emb = _ollama_embed(item["text"][:1000], model=embed_model)
            if c_emb is not None:
                vec_score = _cosine_sim(q_emb, c_emb)

        final_score = (0.65 * vec_score + 0.35 * lex) if q_emb is not None and vec_score > 0 else lex
        scored.append({
            **item,
            "score": round(final_score * 100, 1),
        })

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


def answer_with_citations(
    question: str,
    chunks: list[dict[str, Any]],
    selected_source: str = "All",
    llm_model: str = "llama3.2",
) -> dict[str, Any]:
    matches = hybrid_retrieve(question, chunks, selected_source=selected_source, top_k=3)
    if not matches:
        return {
            "answer": "Koi matching context nahi mila. Pehle notes/code folder index karo ya filter 'All' rakho.",
            "citations": [],
        }

    context_blocks = "\n\n".join(
        f"[{m['source']} | Chunk #{m['chunk_id']} | Relevance: {m['score']}%]\n{m['text']}"
        for m in matches
    )
    prompt = (
        "Answer the user's question using ONLY the provided context snippets. "
        "Cite sources inline like [source_name#chunk_id]. If the context is insufficient, say so clearly.\n\n"
        f"Context:\n{context_blocks}\n\nQuestion: {question}\nAnswer:"
    )

    llm_answer = _ollama_generate(prompt, model=llm_model)
    if not llm_answer:
        llm_answer = (
            "Ollama se live response nahi aaya, lekin sabse relevant retrieved snippets yeh hain:\n\n"
            + "\n\n".join(
                f"- **{m['source']} (Chunk #{m['chunk_id']}, {m['score']}%)**: {m['text'][:240]}..."
                for m in matches
            )
        )

    return {
        "answer": llm_answer,
        "citations": matches,
    }
