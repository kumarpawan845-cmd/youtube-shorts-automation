"""Edge-TTS voiceover synthesis and modern Shorts ASS caption generation."""

from __future__ import annotations

import asyncio
import inspect
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import edge_tts

logger = logging.getLogger(__name__)

FALLBACK_VOICES = [
    "en-US-GuyNeural",
    "en-US-ChristopherNeural",
    "en-US-AriaNeural",
]


@dataclass(frozen=True)
class WordTiming:
    text: str
    start_ms: int
    end_ms: int


def _ticks_to_ms(ticks: int | float) -> int:
    """Convert Edge-TTS 100-nanosecond ticks to milliseconds."""
    return int(round(float(ticks) / 10_000.0))


def _format_ass_time(ms: int) -> str:
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    centis = millis // 10
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centis:02d}"


def _escape_ass_text(text: str) -> str:
    """Escape characters that have special meaning inside ASS dialogue lines."""
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", " ")
        .strip()
    )


def _hex_to_ass_bgr(hex_color: str, fallback: str = "00EAFF") -> str:
    """Convert '#RRGGBB' into ASS 'BBGGRR' hex color string."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6 or not re.fullmatch(r"[0-9A-Fa-f]{6}", cleaned):
        return fallback
    rr, gg, bb = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    return f"{bb}{gg}{rr}".upper()


def _split_sentence_to_words(sentence: str, start_ms: int, duration_ms: int) -> list[WordTiming]:
    words = [w for w in sentence.split() if w.strip()]
    if not words:
        return []
    total_chars = sum(max(1, len(w)) for w in words)
    cursor = float(start_ms)
    result: list[WordTiming] = []
    for idx, word in enumerate(words):
        share = (max(1, len(word)) / total_chars) * duration_ms
        word_start = int(round(cursor))
        if idx == len(words) - 1:
            word_end = start_ms + max(duration_ms, 80)
        else:
            word_end = max(word_start + 40, int(round(cursor + share)))
        result.append(WordTiming(text=word, start_ms=word_start, end_ms=word_end))
        cursor += share
    return result


def chunk_words(
    words: list[WordTiming],
    *,
    max_words: int = 3,
    max_chars: int = 20,
) -> list[list[WordTiming]]:
    """Group timed words into punchy short phrases suitable for vertical Shorts."""
    chunks: list[list[WordTiming]] = []
    current: list[WordTiming] = []
    current_chars = 0

    for word in words:
        word_len = len(word.text)
        should_break = bool(current) and (
            len(current) >= max_words
            or (current_chars + 1 + word_len > max_chars)
            or current[-1].text.endswith((".", "!", "?", ";", ":"))
        )
        if should_break:
            chunks.append(current)
            current = []
            current_chars = 0
        current.append(word)
        current_chars += word_len + (1 if current_chars else 0)

    if current:
        chunks.append(current)
    return chunks


def align_punctuation(words: list[WordTiming], original_text: str) -> list[WordTiming]:
    """Re-attach trailing sentence punctuation from original script onto WordBoundary tokens."""
    if not words or not original_text.strip():
        return words
    src_tokens = original_text.split()
    src_idx = 0
    aligned: list[WordTiming] = []
    for wt in words:
        norm_w = re.sub(r"[^a-z0-9]", "", wt.text.lower())
        display = wt.text
        if norm_w:
            for lookahead in range(src_idx, min(len(src_tokens), src_idx + 5)):
                raw_tok = src_tokens[lookahead]
                norm_s = re.sub(r"[^a-z0-9]", "", raw_tok.lower())
                if norm_s == norm_w:
                    display = raw_tok
                    src_idx = lookahead + 1
                    break
        aligned.append(WordTiming(text=display, start_ms=wt.start_ms, end_ms=wt.end_ms))
    return aligned


def _wrap_title(title: str, max_line_chars: int = 24) -> str:
    """Wrap title into up to 3 balanced ASS lines separated by \\N."""
    words = title.strip().split()
    if not words:
        return ""
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        candidate = " ".join([*current, word])
        if current and len(candidate) > max_line_chars:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    return r"\N".join(_escape_ass_text(line) for line in lines[:3])


def build_ass_subtitles(
    words: list[WordTiming],
    *,
    output_path: Path,
    badge_text: str = "",
    title_text: str = "",
    channel_name: str = "",
    accent_color_hex: str = "#FFEA00",
    total_duration_ms: int | None = None,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Write a bold, high-contrast ASS subtitle file with active-word highlighting."""
    accent_bgr = _hex_to_ass_bgr(accent_color_hex, fallback="00EAFF")
    highlight_bgr = "00EAFF" if accent_bgr in {"FFFFFF", "000000"} else accent_bgr

    header = f"""[Script Info]
Title: YouTube Short Captions
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
PlayResX: {width}
PlayResY: {height}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Liberation Sans,80,&H00FFFFFF,&H00{highlight_bgr},&H00080C14,&H88000000,-1,0,0,0,100,100,1,0,1,7,3,2,70,70,450,1
Style: Badge,Liberation Sans,34,&H00{highlight_bgr},&H00FFFFFF,&H00080C14,&HCC0A101D,-1,0,0,0,100,100,3,0,3,14,0,8,60,60,165,1
Style: Headline,Liberation Sans,56,&H00FFFFFF,&H00FFFFFF,&H00080C14,&H88000000,-1,0,0,0,100,100,0,0,1,5,2,8,90,90,260,1
Style: Channel,Liberation Sans,30,&HAAFFFFFF,&H00FFFFFF,&H00080C14,&H80000000,-1,0,0,0,100,100,1,0,1,3,1,2,60,60,165,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []

    end_ms = total_duration_ms
    if end_ms is None:
        end_ms = (words[-1].end_ms + 400) if words else 5000

    if badge_text.strip():
        safe_badge = _escape_ass_text(badge_text.strip().upper())
        events.append(
            f"Dialogue: 2,0:00:00.00,{_format_ass_time(end_ms)},Badge,,0,0,0,,  {safe_badge}  "
        )

    if title_text.strip():
        wrapped_title = _wrap_title(title_text, max_line_chars=24)
        events.append(
            f"Dialogue: 2,0:00:00.00,{_format_ass_time(end_ms)},Headline,,0,0,0,,{wrapped_title}"
        )

    if channel_name.strip():
        safe_channel = _escape_ass_text(channel_name.strip())
        events.append(
            f"Dialogue: 1,0:00:00.00,{_format_ass_time(end_ms)},Channel,,0,0,0,,{safe_channel}"
        )

    chunks = chunk_words(words, max_words=3, max_chars=18)
    for chunk_idx, chunk in enumerate(chunks):
        chunk_end = chunk[-1].end_ms
        if chunk_idx + 1 < len(chunks):
            next_start = chunks[chunk_idx + 1][0].start_ms
            # Avoid overlapping next phrase while minimizing flicker on short pauses
            if next_start > chunk_end and (next_start - chunk_end) <= 220:
                chunk_end = next_start
            else:
                chunk_end = min(chunk_end + 80, next_start)
        else:
            chunk_end = max(chunk_end, end_ms - 100)

        for active_idx, active_word in enumerate(chunk):
            seg_start = active_word.start_ms
            if active_idx + 1 < len(chunk):
                seg_end = max(seg_start + 30, chunk[active_idx + 1].start_ms)
            else:
                seg_end = max(seg_start + 40, chunk_end)

            styled_tokens: list[str] = []
            for idx, item in enumerate(chunk):
                token = _escape_ass_text(item.text).upper()
                if idx == active_idx:
                    styled_tokens.append(
                        rf"{{\c&H00{highlight_bgr}&\fscx108\fscy108}}{token}{{\c&H00FFFFFF&\fscx100\fscy100}}"
                    )
                else:
                    styled_tokens.append(token)
            line_text = " ".join(styled_tokens)
            events.append(
                f"Dialogue: 3,{_format_ass_time(seg_start)},{_format_ass_time(seg_end)},Caption,,0,0,0,,{line_text}"
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_path


async def _synthesize_async(
    *,
    text: str,
    voice: str,
    rate: str,
    audio_path: Path,
    timeout_seconds: float = 35.0,
) -> list[WordTiming]:
    init_params = inspect.signature(edge_tts.Communicate.__init__).parameters
    kwargs: dict[str, object] = {"rate": rate}
    if "boundary" in init_params:
        kwargs["boundary"] = "WordBoundary"
    if "receive_timeout" in init_params:
        kwargs["receive_timeout"] = 20

    candidate_voices: list[str] = []
    for candidate in [voice, *FALLBACK_VOICES]:
        if candidate and candidate not in candidate_voices:
            candidate_voices.append(candidate)

    last_error: Exception | None = None
    audio_path.parent.mkdir(parents=True, exist_ok=True)

    for attempt_voice in candidate_voices:
        words: list[WordTiming] = []
        sentences: list[WordTiming] = []
        try:
            async def _run() -> None:
                communicate = edge_tts.Communicate(text, attempt_voice, **kwargs)
                with audio_path.open("wb") as audio_file:
                    async for chunk in communicate.stream():
                        chunk_type = chunk.get("type")
                        if chunk_type == "audio":
                            audio_file.write(chunk["data"])
                        elif chunk_type == "WordBoundary":
                            start_ms = _ticks_to_ms(chunk.get("offset", 0))
                            dur_ms = _ticks_to_ms(chunk.get("duration", 0))
                            token = str(chunk.get("text", "")).strip()
                            if token:
                                words.append(
                                    WordTiming(
                                        text=token,
                                        start_ms=start_ms,
                                        end_ms=start_ms + max(dur_ms, 60),
                                    )
                                )
                        elif chunk_type == "SentenceBoundary":
                            start_ms = _ticks_to_ms(chunk.get("offset", 0))
                            dur_ms = _ticks_to_ms(chunk.get("duration", 0))
                            sentence = str(chunk.get("text", "")).strip()
                            if sentence:
                                sentences.extend(
                                    _split_sentence_to_words(sentence, start_ms, dur_ms)
                                )

            await asyncio.wait_for(_run(), timeout=timeout_seconds)
            if audio_path.exists() and audio_path.stat().st_size > 0:
                if attempt_voice != voice:
                    logger.info("Fell back to voice %s successfully.", attempt_voice)
                return words if words else sentences
            raise RuntimeError(f"Empty audio returned for voice {attempt_voice}")
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Edge-TTS failed for voice %s (%s: %s); trying next fallback...",
                attempt_voice,
                type(exc).__name__,
                str(exc)[:120],
            )
            audio_path.unlink(missing_ok=True)
            await asyncio.sleep(1.0)

    raise RuntimeError(
        f"Edge-TTS failed for all candidate voices {candidate_voices}: {last_error}"
    ) from last_error


def generate_voiceover_and_captions(
    *,
    text: str,
    voice: str,
    rate: str,
    audio_path: Path,
    captions_path: Path,
    badge_text: str = "",
    title_text: str = "",
    channel_name: str = "",
    accent_color_hex: str = "#00E5FF",
    width: int = 1080,
    height: int = 1920,
) -> tuple[Path, Path, list[WordTiming]]:
    """Synthesize MP3 narration via edge-tts and generate synced ASS captions."""
    cleaned_text = " ".join(text.split()).strip()
    if not cleaned_text:
        raise ValueError("Cannot synthesize empty narration script.")

    words = asyncio.run(
        _synthesize_async(
            text=cleaned_text,
            voice=voice,
            rate=rate,
            audio_path=audio_path,
        )
    )
    if not audio_path.exists() or audio_path.stat().st_size == 0:
        raise RuntimeError("Edge-TTS failed to produce a valid audio file.")

    # Safety fallback if TTS returned audio without boundary metadata
    if not words:
        est_duration_ms = max(4000, int((len(cleaned_text.split()) / 2.6) * 1000))
        words = _split_sentence_to_words(cleaned_text, 0, est_duration_ms)
    else:
        words = align_punctuation(words, cleaned_text)

    build_ass_subtitles(
        words,
        output_path=captions_path,
        badge_text=badge_text,
        title_text=title_text,
        channel_name=channel_name,
        accent_color_hex=accent_color_hex,
        width=width,
        height=height,
    )
    return audio_path, captions_path, words
