import json

import httpx

from ..core.config import settings
from ..core.logging import log
from .retry import RetryableError, with_retry

SYSTEM = """You tailor resumes. RULES: use ONLY facts present in SOURCE_RESUME.
Never invent employers, dates, metrics, skills, achievements, or motivations.
You may rephrase, reorder, and emphasize relevant bullets for the JD.
Output JSON: {"bullets": [...], "summary": "...", "added": [], "removed": []}."""


class TailoringError(RetryableError):
    pass


COVER_EXTRA = """ Also write a short cover letter using ONLY resume facts
(no invented achievements or motivations). Add it as "cover_letter"."""


def validate_tailored(out: dict) -> dict:
    if not isinstance(out, dict) or not isinstance(out.get("bullets"), list):
        raise TailoringError(f"bad tailor shape: {str(out)[:200]}")
    out.setdefault("summary", "")
    out.setdefault("added", [])
    out.setdefault("removed", [])
    return out


async def tailor(source_resume: str, jd: str, cover_required: bool = False) -> dict:
    if not settings.openrouter_api_key:
        raise TailoringError("OPENROUTER_API_KEY not set")
    if not source_resume.strip() or not jd.strip():
        raise TailoringError("empty source_resume or jd")

    async def call():
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
                json={
                    "model": settings.openrouter_model,
                    "messages": [
                        {
                            "role": "system",
                            "content": SYSTEM + (COVER_EXTRA if cover_required else ""),
                        },
                        {
                            "role": "user",
                            "content": f"SOURCE_RESUME:\n{source_resume}\n\nJD:\n{jd}",
                        },
                    ],
                    "response_format": {"type": "json_object"},
                },
            )
            r.raise_for_status()
            try:
                return validate_tailored(
                    json.loads(r.json()["choices"][0]["message"]["content"])
                )
            except (KeyError, IndexError, json.JSONDecodeError) as e:
                raise TailoringError(f"unparseable LLM output: {e}")

    try:
        return await with_retry(call, label="tailor")
    except Exception as e:
        log.error(f"tailor failed: {e}")
        raise
