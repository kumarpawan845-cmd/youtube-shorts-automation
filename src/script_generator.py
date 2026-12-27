"""Generate punchy Tech/AI YouTube Shorts scripts and SEO metadata using Gemini."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-2.5-flash-lite",
]
RETRYABLE_HTTP_CODES = {404, 429, 500, 502, 503, 504}


class ShortScript(BaseModel):
    """Structured output contract returned by Gemini for each Short."""

    topic: str = Field(
        description="Short unique topic label (5-10 words) used for duplicate detection."
    )
    badge: str = Field(
        description="Ultra-short uppercase eyebrow badge shown at the top of the video (2-3 words, e.g. 'AI SECRET', 'TECH FACT')."
    )
    hook: str = Field(
        description="Scroll-stopping opening sentence (max 14 words) that creates immediate curiosity."
    )
    script: str = Field(
        description=(
            "Complete spoken voiceover script including the hook, core insight/fact/tip, "
            "and a quick closing question/CTA. Plain natural spoken English only — no stage "
            "directions, no emojis, no markdown, no bracketed cues, no hashtags. "
            "Aim for 95-130 words (roughly 35-50 seconds spoken)."
        )
    )
    title: str = Field(
        description="YouTube Shorts title, max 85 characters, punchy, accurate, click-worthy without misleading clickbait."
    )
    description: str = Field(
        description="Concise YouTube video description (2-3 helpful sentences) summarizing the fact/tip and inviting comments."
    )
    tags: list[str] = Field(
        description="8-12 relevant lowercase YouTube SEO tags (without #).",
        min_length=5,
        max_length=15,
    )
    hashtags: list[str] = Field(
        description="4-6 relevant hashtags starting with '#', always including '#Shorts'.",
        min_length=3,
        max_length=8,
    )
    visual_queries: list[str] = Field(
        description="3-5 concise vertical stock video search queries (2-4 words each, e.g. 'glowing circuit board', 'server room neon', 'developer coding dark').",
        min_length=2,
        max_length=6,
    )
    accent_color_hex: str = Field(
        default="#00E5FF",
        description="Vibrant hex accent color fitting the topic (e.g. '#00E5FF', '#7C4DFF', '#00E676', '#FFAB00').",
    )

    @field_validator("accent_color_hex")
    @classmethod
    def validate_hex_color(cls, value: str) -> str:
        cleaned = value.strip()
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", cleaned):
            return "#00E5FF"
        return cleaned.upper()

    @field_validator("badge")
    @classmethod
    def clean_badge(cls, value: str) -> str:
        cleaned = re.sub(r"[^A-Za-z0-9 &+\-']", "", value).strip().upper()
        return cleaned[:24] or "TECH FACT"

    @field_validator("hashtags")
    @classmethod
    def ensure_shorts_hashtag(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in values:
            tag = raw.strip().replace(" ", "")
            if not tag:
                continue
            if not tag.startswith("#"):
                tag = f"#{tag}"
            key = tag.lower()
            if key not in seen:
                seen.add(key)
                normalized.append(tag)
        if "#shorts" not in seen:
            normalized.insert(0, "#Shorts")
        return normalized[:8]


def get_mock_script(topic_override: str | None = None) -> ShortScript:
    """Deterministic sample script for offline dry-run verification without a Gemini API key."""
    topic = topic_override or "Why SSDs get slower when they are nearly full"
    return ShortScript(
        topic=topic,
        badge="TECH FACT",
        hook="Your fast SSD secretly slows down once it hits eighty percent full.",
        script=(
            "Your fast SSD secretly slows down once it hits eighty percent full. "
            "Here is why. Unlike old hard drives, modern SSDs use flash cells that "
            "cannot overwrite data in place. They have to erase an entire block first. "
            "When your drive has plenty of free space, the controller uses spare cells "
            "as a turbo cache and cleans up old blocks quietly in the background. "
            "Once your drive fills up, that buffer shrinks, so every save triggers extra "
            "shuffling behind the scenes. That slows speeds down and wears cells out faster. "
            "Quick fix: always keep at least fifteen to twenty percent free. "
            "How full is your main drive right now? Drop the number below."
        ),
        title="Why Your SSD Secretly Slows Down at 80% Full",
        description=(
            "Ever wondered why a blazing-fast NVMe SSD suddenly feels sluggish? "
            "Here's how flash cache and garbage collection work — plus the simple 20% rule "
            "to keep your drive fast and healthy."
        ),
        tags=[
            "tech facts",
            "ssd",
            "computer tips",
            "pc performance",
            "hardware explained",
            "tech tips",
            "storage",
            "nvme",
            "did you know",
        ],
        hashtags=["#Shorts", "#TechFacts", "#PCTips", "#SSD", "#Technology"],
        visual_queries=[
            "computer microchip glowing",
            "data center server lights",
            "coding dark screen",
            "laptop technology closeup",
        ],
        accent_color_hex="#00E5FF",
    )


def _build_prompt(
    *,
    niche: str,
    target_duration_seconds: int,
    recent_topics: list[str],
    topic_override: str | None,
) -> str:
    min_words = max(65, int(target_duration_seconds * 2.2))
    max_words = max(min_words + 25, int(target_duration_seconds * 2.9))

    avoid_block = ""
    if recent_topics:
        listed = "\n".join(f"- {t}" for t in recent_topics[-40:])
        avoid_block = (
            "\nPreviously covered topics (DO NOT repeat or closely paraphrase any of these):\n"
            f"{listed}\n"
        )

    topic_instruction = (
        f"Write this Short specifically about: {topic_override}"
        if topic_override
        else (
            "Choose ONE fascinating, surprising, genuinely useful, and factually accurate "
            f"topic from this niche: {niche}."
        )
    )

    return f"""You are an expert YouTube Shorts scriptwriter and SEO strategist.

{topic_instruction}
{avoid_block}
Quality rules:
1. Hook (first sentence): Must grab attention within 2 seconds with a surprising fact, hidden feature, or counterintuitive insight.
2. Body: Fast-paced, crystal-clear, zero fluff. Short punchy sentences that sound awesome spoken aloud.
3. Accuracy: Only share real, well-established tech/AI concepts, tips, or facts — never invent statistics or fake features.
4. Ending: End with a crisp 1-sentence actionable takeaway OR engaging question to spark comments.
5. Spoken script rules: {min_words} to {max_words} words (~{target_duration_seconds} seconds). Plain text ONLY — NO emojis, NO hashtags, NO asterisks, NO markdown, NO [music] or [pause] cues. Spell out awkward symbols (say "percent" instead of "%", "dollars" instead of "$") when helpful for natural TTS pronunciation.
6. Title: High-retention, accurate, <= 85 characters, do NOT cram #Shorts into the title if it hurts readability (it will be appended in the description).
7. Visual queries: Concrete visual concepts that work well as vertical 9:16 tech B-roll.
"""


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"Gemini response did not contain valid JSON: {raw_text[:300]!r}")
    return json.loads(text[start : end + 1])


def generate_short_script(
    *,
    api_key: str,
    model: str,
    niche: str,
    target_duration_seconds: int = 42,
    recent_topics: list[str] | None = None,
    topic_override: str | None = None,
) -> ShortScript:
    """Call Google Gemini via google-genai SDK and return a validated ShortScript."""
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it to your environment / GitHub Secrets "
            "(or pass --mock-script for an offline dry-run)."
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    prompt = _build_prompt(
        niche=niche,
        target_duration_seconds=target_duration_seconds,
        recent_topics=recent_topics or [],
        topic_override=topic_override,
    )

    candidate_models: list[str] = []
    for candidate in [model, *FALLBACK_MODELS]:
        if candidate and candidate not in candidate_models:
            candidate_models.append(candidate)

    response = None
    last_error: Exception | None = None
    for idx, active_model in enumerate(candidate_models):
        attempts = 2 if idx == 0 else 1
        for attempt in range(1, attempts + 1):
            try:
                if active_model != model:
                    logger.info("Trying fallback Gemini model: %s", active_model)
                response = client.models.generate_content(
                    model=active_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=ShortScript,
                        temperature=0.85,
                    ),
                )
                break
            except Exception as exc:
                status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                if status_code not in RETRYABLE_HTTP_CODES:
                    raise
                last_error = exc
                wait_s = 3 * attempt
                logger.warning(
                    "Gemini model %s returned HTTP %s (attempt %d/%d); %s",
                    active_model,
                    status_code,
                    attempt,
                    attempts,
                    f"retrying in {wait_s}s..." if attempt < attempts else "falling back...",
                )
                if attempt < attempts:
                    time.sleep(wait_s)
        if response is not None:
            if active_model != model:
                logger.info("Successfully generated script with fallback model %s.", active_model)
            break

    if response is None:
        raise RuntimeError(
            f"All Gemini candidate models failed ({candidate_models}): {last_error}"
        ) from last_error

    # Prefer SDK-parsed Pydantic object if available, otherwise parse raw JSON text.
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, ShortScript):
        return parsed
    if isinstance(parsed, dict):
        return ShortScript.model_validate(parsed)

    raw_text = (getattr(response, "text", None) or "").strip()
    if not raw_text:
        raise RuntimeError(f"Gemini returned an empty response.")
    return ShortScript.model_validate(_extract_json_object(raw_text))
