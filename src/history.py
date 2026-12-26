"""Persistent upload history ledger for avoiding duplicate topics."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def load_history(path: Path) -> list[dict[str, Any]]:
    """Load past generated/uploaded Shorts metadata from JSON."""
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError(f"Expected JSON list in {path}, got {type(data).__name__}")
    return data


def get_recent_topics(path: Path, limit: int = 50) -> list[str]:
    """Return the most recent topic and title strings to avoid duplicates."""
    entries = load_history(path)
    recent = entries[-limit:] if limit > 0 else entries
    topics: list[str] = []
    for entry in recent:
        topic = str(entry.get("topic", "")).strip()
        title = str(entry.get("title", "")).strip()
        if topic:
            topics.append(topic)
        elif title:
            topics.append(title)
    return topics


def record_upload(
    path: Path,
    *,
    topic: str,
    title: str,
    video_id: str,
    privacy_status: str,
    publish_at: str | None = None,
    duration_seconds: float | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Append a newly published Short to the history JSON ledger."""
    entries = load_history(path)
    record: dict[str, Any] = {
        "topic": topic,
        "title": title,
        "video_id": video_id,
        "youtube_url": f"https://youtube.com/shorts/{video_id}",
        "privacy_status": privacy_status,
        "publish_at": publish_at,
        "duration_seconds": round(duration_seconds, 2) if duration_seconds is not None else None,
        "model": model,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    entries.append(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return record
