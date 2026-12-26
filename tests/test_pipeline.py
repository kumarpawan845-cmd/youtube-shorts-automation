"""Unit tests for script schema, captions, history ledger, config, and YouTube metadata."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from config import Settings
from src.history import get_recent_topics, load_history, record_upload
from src.script_generator import ShortScript, _extract_json_object, get_mock_script
from src.voiceover import (
    WordTiming,
    _hex_to_ass_bgr,
    align_punctuation,
    build_ass_subtitles,
    chunk_words,
)
from src.youtube_uploader import build_video_metadata


def test_mock_script_is_valid_and_has_shorts_hashtag() -> None:
    script = get_mock_script()
    assert "#Shorts" in script.hashtags
    assert len(script.title) <= 100
    assert len(script.script.split()) >= 60
    assert script.accent_color_hex.startswith("#")


def test_script_validator_normalizes_hashtags_and_color() -> None:
    data = get_mock_script().model_dump()
    data["hashtags"] = ["ai", "tech tips", "AI"]
    data["accent_color_hex"] = "not-a-color"
    data["badge"] = "ai secret!!!"
    script = ShortScript.model_validate(data)
    assert "#Shorts" in script.hashtags
    assert "#ai" in script.hashtags
    assert "#techtips" in script.hashtags
    assert len([h for h in script.hashtags if h.lower() == "#ai"]) == 1
    assert script.accent_color_hex == "#00E5FF"
    assert script.badge == "AI SECRET"


def test_extract_json_object_strips_fences() -> None:
    raw = '```json\n{"hello": "world", "n": 42}\n```'
    assert _extract_json_object(raw) == {"hello": "world", "n": 42}


def test_chunk_words_breaks_on_sentence_and_length() -> None:
    words = [
        WordTiming("One", 0, 200),
        WordTiming("two.", 200, 450),
        WordTiming("Three", 500, 700),
        WordTiming("four", 700, 900),
        WordTiming("five", 900, 1100),
        WordTiming("six", 1100, 1300),
    ]
    chunks = chunk_words(words, max_words=3, max_chars=18)
    assert [[w.text for w in c] for c in chunks] == [
        ["One", "two."],
        ["Three", "four", "five"],
        ["six"],
    ]


def test_build_ass_subtitles_creates_valid_events(tmp_path: Path) -> None:
    out = tmp_path / "captions.ass"
    words = [
        WordTiming("AI", 0, 300),
        WordTiming("just", 300, 600),
        WordTiming("changed!", 600, 1000),
    ]
    build_ass_subtitles(
        words,
        output_path=out,
        badge_text="AI SECRET",
        title_text="How AI Just Changed Everything",
        channel_name="@TechBytes",
        accent_color_hex="#00E5FF",
    )
    content = out.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in content
    assert "PlayResY: 1920" in content
    assert "AI SECRET" in content
    assert "Headline" in content
    assert "@TechBytes" in content
    assert r"{\c&H00FFE500&\fscx108\fscy108}AI" in content
    assert content.count("Dialogue: 3,") == 3


def test_align_punctuation_restores_sentence_breaks() -> None:
    raw = [
        WordTiming("Here", 0, 150),
        WordTiming("is", 150, 250),
        WordTiming("why", 250, 450),
        WordTiming("Unlike", 550, 800),
    ]
    aligned = align_punctuation(raw, "Here is why. Unlike old drives,")
    assert [w.text for w in aligned] == ["Here", "is", "why.", "Unlike"]
    chunks = chunk_words(aligned, max_words=3, max_chars=18)
    assert [[w.text for w in c] for c in chunks] == [["Here", "is", "why."], ["Unlike"]]


def test_hex_to_ass_bgr() -> None:
    assert _hex_to_ass_bgr("#FFAA00") == "00AAFF"
    assert _hex_to_ass_bgr("invalid", fallback="00EAFF") == "00EAFF"


def test_history_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    assert load_history(path) == []
    assert get_recent_topics(path) == []

    record_upload(
        path,
        topic="Topic A",
        title="Title A",
        video_id="abc123",
        privacy_status="public",
        duration_seconds=41.234,
        model="gemini-3.5-flash-lite",
    )
    record_upload(
        path,
        topic="Topic B",
        title="Title B",
        video_id="xyz789",
        privacy_status="private",
        publish_at="2026-12-27T13:00:00Z",
    )
    entries = json.loads(path.read_text(encoding="utf-8"))
    assert len(entries) == 2
    assert entries[0]["youtube_url"] == "https://youtube.com/shorts/abc123"
    assert entries[0]["duration_seconds"] == 41.23
    assert get_recent_topics(path, limit=1) == ["Topic B"]


def test_youtube_metadata_immediate_public_and_scheduled() -> None:
    script = get_mock_script()
    body_pub, publish_at = build_video_metadata(
        script,
        privacy_status="public",
        publish_delay_hours=0,
    )
    assert publish_at is None
    assert body_pub["status"]["privacyStatus"] == "public"
    assert body_pub["status"]["selfDeclaredMadeForKids"] is False
    assert "#shorts" in body_pub["snippet"]["description"].lower()

    body_sched, publish_at_sched = build_video_metadata(
        script,
        privacy_status="public",
        publish_delay_hours=3,
    )
    assert publish_at_sched is not None and publish_at_sched.endswith("Z")
    # YouTube requires private when publishAt is set
    assert body_sched["status"]["privacyStatus"] == "private"
    assert body_sched["status"]["publishAt"] == publish_at_sched


def test_settings_rejects_invalid_privacy() -> None:
    with pytest.raises(ValueError):
        Settings.from_env(privacy_override="friends_only")
