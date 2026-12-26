"""Background visual sourcing (Pexels vertical stock video + FFmpeg animated fallback)."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

PEXELS_VIDEO_SEARCH_URL = "https://api.pexels.com/videos/search"


def _pick_best_video_file(video: dict) -> str | None:
    """Select the highest-quality vertical MP4 around 1080x1920."""
    files = video.get("video_files") or []
    candidates = [
        f
        for f in files
        if f.get("file_type") == "video/mp4"
        and f.get("link")
        and int(f.get("height") or 0) >= int(f.get("width") or 0)
        and int(f.get("height") or 0) >= 720
    ]
    if not candidates:
        candidates = [
            f for f in files if f.get("file_type") == "video/mp4" and f.get("link")
        ]
    if not candidates:
        return None

    # Prefer portrait HD/Full-HD without grabbing gigantic 4K files on CI runners
    candidates.sort(
        key=lambda f: (
            abs(int(f.get("height") or 1920) - 1920),
            -int(f.get("width") or 0),
        )
    )
    return str(candidates[0]["link"])


def fetch_pexels_clips(
    *,
    queries: list[str],
    api_key: str,
    dest_dir: Path,
    max_clips: int = 4,
    timeout: int = 30,
) -> list[Path]:
    """Download vertical stock video clips from Pexels matching Gemini's queries."""
    if not api_key:
        return []

    dest_dir.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": api_key}
    downloaded: list[Path] = []
    seen_video_ids: set[int] = set()

    for query in queries:
        if len(downloaded) >= max_clips:
            break
        try:
            resp = requests.get(
                PEXELS_VIDEO_SEARCH_URL,
                headers=headers,
                params={
                    "query": query,
                    "orientation": "portrait",
                    "size": "medium",
                    "per_page": 6,
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            videos = resp.json().get("videos") or []
        except Exception as exc:
            logger.warning("Pexels search failed for %r: %s", query, exc)
            continue

        for video in videos:
            if len(downloaded) >= max_clips:
                break
            vid_id = int(video.get("id") or 0)
            if not vid_id or vid_id in seen_video_ids:
                continue
            link = _pick_best_video_file(video)
            if not link:
                continue
            out_path = dest_dir / f"pexels_{len(downloaded) + 1}_{vid_id}.mp4"
            try:
                with requests.get(link, stream=True, timeout=timeout) as dl:
                    dl.raise_for_status()
                    with out_path.open("wb") as fh:
                        for chunk in dl.iter_content(chunk_size=65536):
                            if chunk:
                                fh.write(chunk)
                if out_path.stat().st_size > 100_000:
                    seen_video_ids.add(vid_id)
                    downloaded.append(out_path)
                else:
                    out_path.unlink(missing_ok=True)
            except Exception as exc:
                logger.warning("Failed downloading Pexels clip %s: %s", vid_id, exc)
                out_path.unlink(missing_ok=True)

    return downloaded


def generate_animated_tech_background(
    *,
    output_path: Path,
    duration_seconds: float,
    accent_color_hex: str = "#00E5FF",
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
) -> Path:
    """Create a sleek dark animated tech background purely with FFmpeg (zero external assets)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    hex_clean = accent_color_hex.strip().lstrip("#")
    if len(hex_clean) != 6:
        hex_clean = "00E5FF"
    accent_ff = f"0x{hex_clean}"

    dur = max(3.0, float(duration_seconds))
    gw = max(90, width // 6)
    gh = max(160, height // 6)
    # Render smooth plasma auras at 1/6 resolution (~36x faster) and bilinear-upscale,
    # then overlay subtle crisp grid lines + vignette at full 1080x1920.
    filter_complex = (
        f"color=c=0x070B14:s={gw}x{gh}:r={fps}:d={dur:.2f}[base];"
        f"color=c={accent_ff}@0.28:s={gw}x{gh}:r={fps}:d={dur:.2f},"
        f"format=rgba,geq="
        f"r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
        f"a='max(0,min(255,215*exp(-((X-{gw}/2-{gw}*0.18*sin(T*0.75))^2+(Y-{gh}*0.35-{gh}*0.10*cos(T*0.55))^2)/(2*({gw}*0.44)^2))))'"
        f"[glow1];"
        f"color=c=0x6A3DF0@0.24:s={gw}x{gh}:r={fps}:d={dur:.2f},"
        f"format=rgba,geq="
        f"r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
        f"a='max(0,min(255,195*exp(-((X-{gw}/2+{gw}*0.20*cos(T*0.62))^2+(Y-{gh}*0.70+{gh}*0.08*sin(T*0.48))^2)/(2*({gw}*0.50)^2))))'"
        f"[glow2];"
        f"[base][glow1]overlay=shortest=1:format=auto[tmp1];"
        f"[tmp1][glow2]overlay=shortest=1:format=auto,"
        f"scale={width}:{height}:flags=bilinear,"
        f"drawgrid=w=90:h=90:t=2:c=white@0.045,"
        f"vignette=PI/4.5,format=yuv420p[out]"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-t",
        f"{dur:.2f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        str(output_path),
    ]
    subprocess.run(cmd, check=True)
    return output_path
