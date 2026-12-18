"""Shared JARVIS Q&A pipeline."""

from __future__ import annotations

from jarvis.ollama import SYSTEM_PROMPT, chat
from jarvis.voice import strip_followups, strip_spoken_answer


def ask_jarvis(
    prompt: str,
    context: str,
    *,
    model: str,
    history: list[dict] | None = None,
    spoken: bool = False,
) -> tuple[str, str]:
    """Return (answer, error)."""
    prompt = str(prompt or "").strip()
    if not prompt:
        return "", "Ask a question first."

    llm_messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if spoken:
        llm_messages[0]["content"] += (
            "\n\nVOICE MODE: Reply in 2–4 short spoken sentences, like a calm manager "
            "briefing someone in person. Use contractions (you've, it's, we're). "
            "No bullet points, markdown, lists, or stiff formal phrasing. "
            "Give only the factual answer in statements — never end with a question mark. "
            "No closing line or invitation (no 'what's next', 'anything else', 'let me know', "
            "'would you like', 'do you want', 'how can I help', or similar)."
        )
    for item in history or []:
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            llm_messages.append({"role": role, "content": content})

    llm_messages.append(
        {
            "role": "user",
            "content": f"DATA SNAPSHOT:\n\n{context}\n\n---\n\nQUESTION:\n{prompt}",
        }
    )
    answer, err = chat(llm_messages, model=model)
    if answer:
        answer = strip_spoken_answer(answer) if spoken else strip_followups(answer)
    return answer, err
