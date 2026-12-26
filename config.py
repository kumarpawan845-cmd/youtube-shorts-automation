"""Centralized configuration for the automated YouTube Shorts pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        return int(value.strip())
    except ValueError as exc:
        raise ValueError(f"Expected integer env value, got {value!r}") from exc


@dataclass(frozen=True)
class Settings:
    # Gemini API
    gemini_api_key: str
    gemini_model: str

    # YouTube OAuth2
    youtube_client_id: str
    youtube_client_secret: str
    youtube_refresh_token: str

    # Optional stock video source
    pexels_api_key: str

    # Content & voice settings
    channel_niche: str
    channel_name: str
    target_duration_seconds: int
    tts_voice: str
    tts_rate: str

    # Video specs (9:16 YouTube Short)
    video_width: int = 1080
    video_height: int = 1920
    video_fps: int = 30
    enable_background_bed: bool = True

    # Publishing settings
    youtube_privacy_status: str = "public"
    publish_delay_hours: int = 0
    youtube_category_id: str = "28"
    youtube_default_language: str = "en"

    # Paths
    history_path: Path = ROOT_DIR / "state" / "history.json"
    output_dir: Path = ROOT_DIR / "build"

    @classmethod
    def from_env(
        cls,
        *,
        privacy_override: str | None = None,
        output_dir_override: Path | None = None,
    ) -> Settings:
        privacy = (
            privacy_override
            or os.getenv("YOUTUBE_PRIVACY_STATUS", "public")
        ).strip().lower()
        if privacy not in {"public", "unlisted", "private"}:
            raise ValueError(
                f"Invalid privacy status {privacy!r}. Choose public, unlisted, or private."
            )

        history_raw = os.getenv("HISTORY_PATH", "").strip()
        history_path = Path(history_raw) if history_raw else ROOT_DIR / "state" / "history.json"
        if not history_path.is_absolute():
            history_path = ROOT_DIR / history_path

        output_dir = output_dir_override or (ROOT_DIR / "build")

        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
            or "gemini-3.5-flash-lite",
            youtube_client_id=os.getenv("YOUTUBE_CLIENT_ID", "").strip(),
            youtube_client_secret=os.getenv("YOUTUBE_CLIENT_SECRET", "").strip(),
            youtube_refresh_token=os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip(),
            pexels_api_key=os.getenv("PEXELS_API_KEY", "").strip(),
            channel_niche=os.getenv(
                "CHANNEL_NICHE",
                "Tech and AI facts, hidden features, productivity tips, and emerging breakthroughs",
            ).strip(),
            channel_name=os.getenv("CHANNEL_NAME", "").strip(),
            target_duration_seconds=_parse_int(os.getenv("TARGET_DURATION_SECONDS"), 42),
            tts_voice=os.getenv("TTS_VOICE", "en-US-GuyNeural").strip()
            or "en-US-GuyNeural",
            tts_rate=os.getenv("TTS_RATE", "+8%").strip() or "+8%",
            enable_background_bed=_parse_bool(os.getenv("ENABLE_BACKGROUND_BED"), True),
            youtube_privacy_status=privacy,
            publish_delay_hours=max(0, _parse_int(os.getenv("PUBLISH_DELAY_HOURS"), 0)),
            youtube_category_id=os.getenv("YOUTUBE_CATEGORY_ID", "28").strip() or "28",
            youtube_default_language=os.getenv("YOUTUBE_DEFAULT_LANGUAGE", "en").strip() or "en",
            history_path=history_path,
            output_dir=output_dir,
        )
