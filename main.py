"""CLI entrypoint for automated daily YouTube Shorts generation and upload."""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from pathlib import Path

from config import Settings
from src.history import get_recent_topics, record_upload
from src.script_generator import generate_short_script, get_mock_script
from src.video_builder import assemble_short_video, probe_duration
from src.visuals import fetch_pexels_clips, generate_animated_tech_background
from src.voiceover import generate_voiceover_and_captions
from src.youtube_uploader import upload_short

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("shorts-pipeline")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a vertical Tech/AI YouTube Short and upload it automatically."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate video & metadata locally without uploading to YouTube or modifying history.",
    )
    parser.add_argument(
        "--topic",
        type=str,
        default=None,
        help="Optional specific topic override instead of letting Gemini pick one.",
    )
    parser.add_argument(
        "--privacy",
        choices=["public", "unlisted", "private"],
        default=None,
        help="Override YOUTUBE_PRIVACY_STATUS for this run.",
    )
    parser.add_argument(
        "--mock-script",
        action="store_true",
        help="Use a built-in sample script instead of calling Gemini (for offline testing).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory for rendered media and metadata outputs (default: ./build).",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep intermediate audio/background/clip files after rendering.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    settings = Settings.from_env(
        privacy_override=args.privacy,
        output_dir_override=args.output_dir,
    )

    output_dir = settings.output_dir.resolve()
    work_dir = output_dir / "work"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    # 1. Generate script & SEO metadata
    recent_topics = get_recent_topics(settings.history_path, limit=50)
    if args.mock_script:
        logger.info("Using built-in mock Tech/AI script (--mock-script).")
        script = get_mock_script(topic_override=args.topic)
        model_used = "mock"
    else:
        logger.info(
            "Generating Short script with Gemini (%s), avoiding %d past topics...",
            settings.gemini_model,
            len(recent_topics),
        )
        script = generate_short_script(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            niche=settings.channel_niche,
            target_duration_seconds=settings.target_duration_seconds,
            recent_topics=recent_topics,
            topic_override=args.topic,
        )
        model_used = settings.gemini_model

    logger.info("Title: %s", script.title)
    logger.info("Topic: %s (%d words)", script.topic, len(script.script.split()))

    metadata_path = output_dir / "latest_metadata.json"
    metadata_path.write_text(
        json.dumps(script.model_dump(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # 2. Synthesize voiceover + synced ASS captions
    logger.info("Synthesizing voiceover with Edge-TTS (%s, rate=%s)...", settings.tts_voice, settings.tts_rate)
    audio_path = work_dir / "voiceover.mp3"
    captions_path = work_dir / "captions.ass"
    generate_voiceover_and_captions(
        text=script.script,
        voice=settings.tts_voice,
        rate=settings.tts_rate,
        audio_path=audio_path,
        captions_path=captions_path,
        badge_text=script.badge,
        title_text=script.title,
        channel_name=settings.channel_name,
        accent_color_hex=script.accent_color_hex,
        width=settings.video_width,
        height=settings.video_height,
    )
    voice_duration = probe_duration(audio_path)
    logger.info("Voiceover duration: %.2fs", voice_duration)

    # 3. Source vertical visuals (Pexels if key configured, otherwise sleek FFmpeg animated tech bg)
    bg_clips: list[Path] = []
    if settings.pexels_api_key:
        logger.info("Searching Pexels for vertical stock clips: %s", script.visual_queries)
        bg_clips = fetch_pexels_clips(
            queries=script.visual_queries,
            api_key=settings.pexels_api_key,
            dest_dir=work_dir / "pexels",
            max_clips=4,
        )
        logger.info("Downloaded %d Pexels background clip(s).", len(bg_clips))

    if not bg_clips:
        logger.info(
            "Generating animated tech background locally with FFmpeg (accent=%s)...",
            script.accent_color_hex,
        )
        animated_bg = generate_animated_tech_background(
            output_path=work_dir / "animated_bg.mp4",
            duration_seconds=voice_duration + 0.8,
            accent_color_hex=script.accent_color_hex,
            width=settings.video_width,
            height=settings.video_height,
            fps=settings.video_fps,
        )
        bg_clips = [animated_bg]

    # 4. Assemble & validate final 9:16 Short
    final_video_path = output_dir / "latest_short.mp4"
    _, stats = assemble_short_video(
        background_clips=bg_clips,
        voiceover_path=audio_path,
        captions_path=captions_path,
        output_path=final_video_path,
        work_dir=work_dir,
        accent_color_hex=script.accent_color_hex,
        width=settings.video_width,
        height=settings.video_height,
        fps=settings.video_fps,
        enable_background_bed=settings.enable_background_bed,
    )
    logger.info(
        "Rendered %s (%.2fs, %.2f MB)",
        final_video_path,
        stats["duration_seconds"],
        stats["size_mb"],
    )

    if not args.keep_temp:
        shutil.rmtree(work_dir, ignore_errors=True)

    # 5. Upload to YouTube (unless dry-run)
    if args.dry_run:
        logger.info("Dry-run complete — skipping YouTube upload and history update.")
        return 0

    upload_result = upload_short(
        video_path=final_video_path,
        script=script,
        client_id=settings.youtube_client_id,
        client_secret=settings.youtube_client_secret,
        refresh_token=settings.youtube_refresh_token,
        privacy_status=settings.youtube_privacy_status,
        publish_delay_hours=settings.publish_delay_hours,
        category_id=settings.youtube_category_id,
        default_language=settings.youtube_default_language,
    )

    record_upload(
        settings.history_path,
        topic=script.topic,
        title=upload_result["title"],
        video_id=upload_result["video_id"],
        privacy_status=upload_result["privacy_status"],
        publish_at=upload_result["publish_at"],
        duration_seconds=stats["duration_seconds"],
        model=model_used,
    )
    logger.info("Published & recorded: %s", upload_result["youtube_url"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
