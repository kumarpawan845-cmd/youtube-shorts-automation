"""YouTube Data API v3 uploader using headless OAuth2 refresh token credentials."""

from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.script_generator import ShortScript

logger = logging.getLogger(__name__)

YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
RETRIABLE_STATUS_CODES = {500, 502, 503, 504}
MAX_RETRIES = 6


def build_video_metadata(
    script: ShortScript,
    *,
    privacy_status: str = "public",
    publish_delay_hours: int = 0,
    category_id: str = "28",
    default_language: str = "en",
) -> tuple[dict[str, Any], str | None]:
    """Build YouTube videos.insert request body with Shorts-optimized SEO metadata."""
    hashtags_line = " ".join(script.hashtags)
    description = f"{script.description.strip()}\n\n{hashtags_line}".strip()
    if "#shorts" not in description.lower():
        description = f"{description}\n#Shorts"

    title = script.title.strip()
    if len(title) > 100:
        title = title[:97].rstrip() + "..."

    # YouTube requires privacyStatus='private' whenever publishAt is supplied
    publish_at_iso: str | None = None
    effective_privacy = privacy_status
    if publish_delay_hours > 0:
        publish_dt = datetime.now(timezone.utc) + timedelta(hours=publish_delay_hours)
        publish_at_iso = publish_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        effective_privacy = "private"

    status_block: dict[str, Any] = {
        "privacyStatus": effective_privacy,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at_iso:
        status_block["publishAt"] = publish_at_iso

    tags = [t.strip().lstrip("#") for t in script.tags if t.strip()][:15]
    # Keep total tag length well under YouTube's 500-char limit
    trimmed_tags: list[str] = []
    char_count = 0
    for tag in tags:
        if char_count + len(tag) + 1 > 450:
            break
        trimmed_tags.append(tag)
        char_count += len(tag) + 1

    body: dict[str, Any] = {
        "snippet": {
            "title": title,
            "description": description[:4900],
            "tags": trimmed_tags,
            "categoryId": category_id,
            "defaultLanguage": default_language,
            "defaultAudioLanguage": default_language,
        },
        "status": status_block,
    }
    return body, publish_at_iso


def upload_short(
    *,
    video_path: Path,
    script: ShortScript,
    client_id: str,
    client_secret: str,
    refresh_token: str,
    privacy_status: str = "public",
    publish_delay_hours: int = 0,
    category_id: str = "28",
    default_language: str = "en",
) -> dict[str, Any]:
    """Upload an MP4 Short to YouTube using OAuth2 refresh token credentials."""
    if not (client_id and client_secret and refresh_token):
        raise RuntimeError(
            "Missing YouTube OAuth credentials. Set YOUTUBE_CLIENT_ID, "
            "YOUTUBE_CLIENT_SECRET, and YOUTUBE_REFRESH_TOKEN."
        )

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    credentials = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=[YOUTUBE_UPLOAD_SCOPE],
    )
    credentials.refresh(Request())

    youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)
    body, publish_at_iso = build_video_metadata(
        script,
        privacy_status=privacy_status,
        publish_delay_hours=publish_delay_hours,
        category_id=category_id,
        default_language=default_language,
    )

    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        chunksize=8 * 1024 * 1024,
        resumable=True,
    )
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    logger.info(
        "Uploading %s to YouTube (privacy=%s, publishAt=%s)...",
        video_path.name,
        body["status"]["privacyStatus"],
        publish_at_iso or "immediate",
    )

    response = None
    retry = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                logger.info("Upload progress: %d%%", int(status.progress() * 100))
        except HttpError as exc:
            if exc.resp.status in RETRIABLE_STATUS_CODES and retry < MAX_RETRIES:
                retry += 1
                sleep_s = (2**retry) + random.random()
                logger.warning(
                    "Retriable HTTP %s during upload; sleeping %.1fs (attempt %d/%d)...",
                    exc.resp.status,
                    sleep_s,
                    retry,
                    MAX_RETRIES,
                )
                time.sleep(sleep_s)
            else:
                raise
        except (OSError, TimeoutError) as exc:
            if retry < MAX_RETRIES:
                retry += 1
                sleep_s = (2**retry) + random.random()
                logger.warning(
                    "Network error (%s) during upload; sleeping %.1fs (attempt %d/%d)...",
                    exc,
                    sleep_s,
                    retry,
                    MAX_RETRIES,
                )
                time.sleep(sleep_s)
            else:
                raise

    video_id = response["id"]
    youtube_url = f"https://youtube.com/shorts/{video_id}"
    logger.info("Upload complete: %s", youtube_url)
    return {
        "video_id": video_id,
        "youtube_url": youtube_url,
        "privacy_status": body["status"]["privacyStatus"],
        "publish_at": publish_at_iso,
        "title": body["snippet"]["title"],
    }
