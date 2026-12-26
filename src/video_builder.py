"""FFmpeg assembly and validation for 9:16 vertical YouTube Shorts."""

from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def probe_duration(media_path: Path) -> float:
    """Return media duration in seconds using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(result.stdout.strip())


def validate_video(video_path: Path) -> dict:
    """Verify final MP4 has valid video + audio streams and non-zero duration."""
    if not video_path.exists() or video_path.stat().st_size == 0:
        raise RuntimeError(f"Output video is missing or empty: {video_path}")

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(video_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    info = json.loads(result.stdout)
    stream_types = {s.get("codec_type") for s in info.get("streams", [])}
    if "video" not in stream_types or "audio" not in stream_types:
        raise RuntimeError(f"Video missing required streams: found {stream_types}")
    duration = float(info.get("format", {}).get("duration") or 0.0)
    if duration < 3.0:
        raise RuntimeError(f"Video duration too short: {duration:.2f}s")
    if duration > 180.0:
        raise RuntimeError(
            f"Video duration ({duration:.2f}s) exceeds YouTube Shorts max (180s)."
        )
    return {
        "duration_seconds": duration,
        "size_mb": video_path.stat().st_size / (1024 * 1024),
        "streams": list(stream_types),
    }


def _normalize_background_clips(
    *,
    clips: list[Path],
    target_duration: float,
    work_dir: Path,
    width: int,
    height: int,
    fps: int,
) -> Path:
    """Scale, center-crop, darken slightly, and loop/concat clips to match narration duration."""
    prepared_dir = work_dir / "prepared_clips"
    prepared_dir.mkdir(parents=True, exist_ok=True)
    concat_inputs: list[Path] = []

    segment_len = max(4.0, target_duration / max(1, len(clips)))
    for idx, clip in enumerate(clips):
        norm_path = prepared_dir / f"seg_{idx:02d}.mp4"
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},"
            f"fps={fps},"
            f"eq=brightness=-0.16:contrast=1.08:saturation=1.12,"
            f"format=yuv420p"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-stream_loop",
            "-1",
            "-i",
            str(clip),
            "-t",
            f"{segment_len + 0.5:.2f}",
            "-an",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            str(norm_path),
        ]
        subprocess.run(cmd, check=True)
        concat_inputs.append(norm_path)

    if len(concat_inputs) == 1:
        return concat_inputs[0]

    list_file = work_dir / "concat.txt"
    list_file.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in concat_inputs) + "\n",
        encoding="utf-8",
    )
    merged_bg = work_dir / "merged_bg.mp4"
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_file),
        "-t",
        f"{target_duration:.2f}",
        "-c",
        "copy",
        str(merged_bg),
    ]
    subprocess.run(cmd, check=True)
    return merged_bg


def assemble_short_video(
    *,
    background_clips: list[Path],
    voiceover_path: Path,
    captions_path: Path,
    output_path: Path,
    work_dir: Path,
    accent_color_hex: str = "#00E5FF",
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    enable_background_bed: bool = True,
) -> tuple[Path, dict]:
    """Combine background video, ASS captions, voiceover, and progress bar into final MP4."""
    if not background_clips:
        raise ValueError("At least one background clip is required.")

    voice_duration = probe_duration(voiceover_path)
    total_duration = voice_duration + 0.65

    if len(background_clips) == 1 and background_clips[0].name == "animated_bg.mp4":
        bg_path = background_clips[0]
    else:
        bg_path = _normalize_background_clips(
            clips=background_clips,
            target_duration=total_duration,
            work_dir=work_dir,
            width=width,
            height=height,
            fps=fps,
        )

    hex_clean = accent_color_hex.strip().lstrip("#")
    if len(hex_clean) != 6:
        hex_clean = "00E5FF"
    bar_color = f"0x{hex_clean}"

    # Ensure captions reside in work_dir so we can reference a simple relative filename
    local_captions = work_dir / "captions.ass"
    if captions_path.resolve() != local_captions.resolve():
        local_captions.write_bytes(captions_path.read_bytes())

    output_path.parent.mkdir(parents=True, exist_ok=True)
    bar_y = height - 125
    bar_height = 10

    # Video filter: static track + smoothly animated progress bar (overlay evaluates x per frame)
    # + crisp ASS captions & badge/title overlays.
    bar_track = (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps},"
        f"drawbox=x=0:y={bar_y}:w={width}:h={bar_height}:color=white@0.20:t=fill[bg_track];"
        f"color=c={bar_color}:s={width}x{bar_height}:r={fps}:d={total_duration:.2f}[bar_fill];"
        f"[bg_track][bar_fill]overlay=x='-{width}+{width}*t/{total_duration:.3f}':y={bar_y}:shortest=1,"
        f"subtitles=captions.ass,format=yuv420p[vout]"
    )
    video_filter = bar_track

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-stream_loop",
        "-1",
        "-i",
        str(bg_path.resolve()),
        "-i",
        str(voiceover_path.resolve()),
    ]

    if enable_background_bed:
        # Ultra-subtle low ambient synth chord bed generated locally (zero copyright risk)
        bed_expr = (
            "0.025*sin(2*PI*110*t)+0.018*sin(2*PI*164.81*t)"
            "+0.014*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.25*t))"
        )
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-i",
                f"aevalsrc='{bed_expr}':s=44100:d={total_duration:.2f}",
            ]
        )
        audio_filter = (
            f"[1:a]apad=pad_dur=0.65,loudnorm=I=-15:TP=-1.5:LRA=11[voice];"
            f"[2:a]lowpass=f=480,afade=t=in:st=0:d=0.6,"
            f"afade=t=out:st={max(0.5, total_duration - 1.2):.2f}:d=1.2[bed];"
            f"[voice][bed]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
        )
    else:
        audio_filter = "[1:a]apad=pad_dur=0.65,loudnorm=I=-15:TP=-1.5:LRA=11[aout]"

    cmd.extend(
        [
            "-filter_complex",
            f"{video_filter};{audio_filter}",
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-t",
            f"{total_duration:.2f}",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-movflags",
            "+faststart",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            str(output_path.resolve()),
        ]
    )

    logger.info("Rendering final Short with FFmpeg (%.1fs)...", total_duration)
    subprocess.run(cmd, cwd=str(work_dir), check=True)
    stats = validate_video(output_path)
    return output_path, stats
