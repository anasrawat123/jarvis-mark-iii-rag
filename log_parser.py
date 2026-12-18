"""Rule-based natural-language log parser (zero external dependencies)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CATEGORY_KEYWORDS: dict[str, set[str]] = {
    "coding": {
        "code", "coding", "python", "c", "c++", "java", "js", "javascript", "html",
        "css", "sql", "sqlite", "git", "github", "debug", "debugging", "dsa",
        "algorithm", "recursion", "pointer", "pointers", "array", "leetcode",
        "api", "bug", "test", "testing", "script",
    },
    "study": {
        "study", "studied", "studying", "lecture", "notes", "exam", "quiz", "viva",
        "math", "maths", "physics", "calculus", "algebra", "revision", "revised",
        "chapter", "syllabus", "assignment", "college", "class",
    },
    "project": {
        "jarvis", "project", "build", "built", "feature", "mvp", "deploy",
        "dashboard", "repo", "architecture", "module", "parser", "prototype",
    },
    "content": {
        "short", "shorts", "reel", "reels", "youtube", "instagram", "video",
        "edit", "edited", "editing", "stickman", "render", "script", "hook",
        "storyboard", "caption", "thumbnail", "channel",
    },
    "fitness": {
        "gym", "workout", "run", "running", "walk", "walking", "exercise",
        "cardio", "push", "pull", "legs", "sleep", "stretch",
    },
    "admin": {
        "email", "emails", "organize", "organized", "clean", "admin", "forms",
        "paperwork", "schedule", "plan", "planning", "errands", "bills",
    },
    "rest": {
        "break", "rest", "nap", "relax", "movie", "music", "friends", "hangout",
        "scroll", "scrolling", "gaming", "game",
    },
}

ENERGY_WORDS: dict[str, int] = {
    # 5 — peak
    "energized": 5, "locked in": 5, "great energy": 5, "great flow": 5,
    "unstoppable": 5, "pumped": 5, "sharp": 5, "super focused": 5,
    # 4 — good
    "focused": 4, "good": 4, "fresh": 4, "motivated": 4, "productive": 4,
    "solid": 4, "calm": 4,
    # 3 — neutral
    "okay": 3, "ok": 3, "decent": 3, "normal": 3, "average": 3, "meh": 3,
    # 2 — low
    "tired": 2, "drained": 2, "sleepy": 2, "sluggish": 2, "distracted": 2,
    "stressed": 2, "low energy": 2, "foggy": 2,
    # 1 — depleted
    "exhausted": 1, "burned out": 1, "burnt out": 1, "dead": 1, "fried": 1,
    "overwhelmed": 1,
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "about",
    "stuck", "blocked", "felt", "feeling", "spent", "today", "just", "very",
    "really", "min", "mins", "minute", "minutes", "hr", "hrs", "hour", "hours",
    "energy", "got", "was", "were", "have", "had", "did", "done", "then", "but",
    "not", "too", "out", "off", "over", "some", "more", "less", "one", "two",
}


@dataclass
class ParsedEntry:
    raw_text: str
    category: str
    duration_min: int | None = None
    energy: int | None = None
    blocker: str | None = None
    tags: list[str] = field(default_factory=list)


def extract_duration_minutes(text: str) -> int | None:
    lower = text.lower()
    # Combined pattern: "1h 20m", "2 hours 15 min"
    combo = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\s*(?:and\s*)?(\d+)\s*(?:m|min|mins|minute|minutes)\b",
        lower,
    )
    if combo:
        hours = float(combo.group(1))
        mins = int(combo.group(2))
        return int(round(hours * 60 + mins))

    # Decimal or integer hours: "1.5h", "2 hours"
    hours_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\b",
        lower,
    )
    if hours_match:
        return int(round(float(hours_match.group(1)) * 60))

    # Minutes only: "45m", "30 mins", "20 minutes"
    mins_match = re.search(
        r"(\d+)\s*(?:m|min|mins|minute|minutes)\b",
        lower,
    )
    if mins_match:
        return int(mins_match.group(1))

    return None


def extract_energy(text: str) -> int | None:
    lower = text.lower()
    # Explicit rating: "energy 4", "energy: 2/5", "e=5"
    explicit = re.search(r"\b(?:energy|mood)\s*[:=]?\s*([1-5])(?:\s*/\s*5)?\b", lower)
    if explicit:
        return int(explicit.group(1))

    # Match longer phrases first
    for phrase in sorted(ENERGY_WORDS.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(phrase)}\b", lower):
            return ENERGY_WORDS[phrase]
    return None


def extract_blocker(text: str) -> str | None:
    match = re.search(
        r"\b(?:stuck on|blocked by|struggled with|issue with|confused by|couldn'?t figure out|problem with)\s+([^,;.\n]+)",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    blocker = match.group(1).strip()
    # Trim trailing energy/time words if user didn't use a comma
    blocker = re.sub(
        r"\s+(?:and\s+)?(?:feeling|energy|mood|tired|drained|focused|exhausted)\b.*$",
        "",
        blocker,
        flags=re.IGNORECASE,
    ).strip()
    if not blocker or blocker.lower() in {"nothing", "none", "n/a", "no issues"}:
        return None
    return blocker[:100]


def detect_category(text: str) -> str:
    tokens = re.findall(r"[a-z0-9+]+", text.lower())
    scores: dict[str, int] = {}
    for cat, keywords in CATEGORY_KEYWORDS.items():
        score = sum(1 for t in tokens if t in keywords)
        if score:
            scores[cat] = score
    if not scores:
        return "other"
    # Prefer more specific categories on ties (project > content > coding > study)
    priority = ["project", "content", "fitness", "coding", "study", "admin", "rest"]
    return max(
        scores.keys(),
        key=lambda c: (scores[c], -(priority.index(c) if c in priority else 99)),
    )


def extract_tags(text: str, category: str, max_tags: int = 4) -> list[str]:
    # Explicit hashtags take priority
    explicit = [t.lower() for t in re.findall(r"#([a-zA-Z0-9_-]+)", text)]
    tags: list[str] = []
    for t in explicit:
        if t not in tags:
            tags.append(t)

    # Pull matching domain keywords as lightweight tags
    if len(tags) < max_tags:
        tokens = re.findall(r"[a-z0-9+]{2,}", text.lower())
        known = CATEGORY_KEYWORDS.get(category, set())
        for tok in tokens:
            if tok in known and tok not in STOPWORDS and tok not in tags:
                tags.append(tok)
                if len(tags) >= max_tags:
                    break
    return tags[:max_tags]


def parse_entry(raw_text: str) -> ParsedEntry:
    cleaned = raw_text.strip()
    category = detect_category(cleaned)
    return ParsedEntry(
        raw_text=cleaned,
        category=category,
        duration_min=extract_duration_minutes(cleaned),
        energy=extract_energy(cleaned),
        blocker=extract_blocker(cleaned),
        tags=extract_tags(cleaned, category),
    )
