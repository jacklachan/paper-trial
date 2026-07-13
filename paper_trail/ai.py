"""AI prefill + answer synthesis. Provider chain: Anthropic -> Groq (free tier),
heuristic fallback if neither key set — the demo must never die on a missing key.
AI drafts, the human confirms in the modal before anything is written."""
from __future__ import annotations

import json
import os
import re

import httpx  # bundled with the anthropic package's deps

ANTHROPIC_MODEL = os.environ.get("PAPER_TRAIL_MODEL", "claude-haiku-4-5-20251001")
GEMINI_MODEL = os.environ.get("PAPER_TRAIL_GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
              "{model}:generateContent")
GROQ_MODEL = os.environ.get("PAPER_TRAIL_GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

_DECISION_HINTS = re.compile(
    r"(we('| ha)ve decided|let'?s go with|final (call|decision)|we'?ll use|"
    r"decision:|going with|we chose|settled on|agreed (on|to))",
    re.IGNORECASE,
)


def _complete(prompt: str, max_tokens: int = 500) -> str | None:
    """One prompt in, text out. Provider chain: Anthropic -> Gemini -> Groq.
    None if nothing works — callers fall back to heuristics."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            import anthropic
            resp = anthropic.Anthropic().messages.create(
                model=ANTHROPIC_MODEL, max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )
            return resp.content[0].text.strip()
        except Exception:
            pass
    if os.environ.get("GEMINI_API_KEY"):
        try:
            r = httpx.post(
                GEMINI_URL.format(model=GEMINI_MODEL),
                headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"maxOutputTokens": max_tokens,
                                         "temperature": 0.2},
                },
                timeout=25,
            )
            r.raise_for_status()
            parts = r.json()["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts).strip()
        except Exception:
            pass
    if os.environ.get("GROQ_API_KEY"):
        try:
            r = httpx.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
                json={
                    "model": GROQ_MODEL,
                    "max_tokens": max_tokens,
                    "temperature": 0.2,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=25,
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            pass
    return None


def _thread_as_text(messages: list[dict], user_names: dict[str, str]) -> str:
    lines = []
    for m in messages[:60]:
        name = user_names.get(m.get("user", ""), m.get("user", "someone"))
        lines.append(f"{name}: {m.get('text', '')}")
    return "\n".join(lines)[:12000]


def prefill_from_thread(messages: list[dict], user_names: dict[str, str]) -> dict:
    """Return {title, decision, rationale, alternatives} draft from thread text."""
    text = _thread_as_text(messages, user_names)
    raw = _complete(
        "This Slack thread contains a team decision. Extract it as JSON "
        'with keys: "title" (short, <60 chars), "decision" (what was '
        'decided, 1-2 sentences), "rationale" (why, 1-2 sentences), '
        '"alternatives" (rejected options, comma-separated, or ""). '
        "Use only what the thread says — no invention. JSON only.\n\n" + text
    )
    if raw:
        try:
            raw = re.sub(r"^```(json)?|```$", "", raw, flags=re.MULTILINE).strip()
            data = json.loads(raw)
            return {k: str(data.get(k, "")) for k in
                    ("title", "decision", "rationale", "alternatives")}
        except Exception:
            pass  # fall through to heuristic
    return _heuristic_prefill(messages, user_names)


def _heuristic_prefill(messages: list[dict], user_names: dict[str, str]) -> dict:
    """No-API fallback: use the most decision-looking message as the draft."""
    best = ""
    for m in messages:
        t = m.get("text", "")
        if _DECISION_HINTS.search(t) and len(t) > len(best):
            best = t
    if not best and messages:
        best = messages[-1].get("text", "")
    best = re.sub(r"<[^>]+>", "", best).strip()
    first_sentence = re.split(r"(?<=[.!?])\s", best)[0][:60] if best else ""
    return {
        "title": first_sentence,
        "decision": best[:300],
        "rationale": "",
        "alternatives": "",
    }


def synthesize_answer(question: str, hits: list) -> str | None:
    """Optional LLM polish over search hits. None -> caller renders raw hits."""
    if not hits:
        return None
    context = "\n\n".join(
        f"[Decision {d.id}] {d.title}\nDecided: {d.decision}\nWhy: {d.rationale}\n"
        f"Alternatives rejected: {d.alternatives}"
        for d, _ in hits[:3]
    )
    return _complete(
        f'Answer this question using ONLY the decision records below: "{question}"\n\n'
        f"{context}\n\n"
        "2-4 sentences, plain language. Reference records as [Decision N]. "
        "If the records don't answer it, say so plainly.",
        max_tokens=350,
    )


def looks_like_decision(text: str) -> bool:
    """Cheap detector for the proactive 'log this?' prompt."""
    return bool(_DECISION_HINTS.search(text or ""))
