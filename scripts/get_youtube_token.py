"""One-time local helper to generate a YouTube Data API v3 OAuth2 refresh token.

Run this ONCE on your own computer after downloading client_secret.json from Google Cloud Console:
    python scripts/get_youtube_token.py client_secret.json

Then copy the three printed values into your GitHub repository Secrets:
    YOUTUBE_CLIENT_ID
    YOUTUBE_CLIENT_SECRET
    YOUTUBE_REFRESH_TOKEN
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def main() -> int:
    secret_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("client_secret.json")
    if not secret_path.exists():
        print(
            f"Error: {secret_path} not found.\n"
            "Download your OAuth 2.0 Desktop App credentials JSON from Google Cloud Console "
            "and pass its path:\n"
            "    python scripts/get_youtube_token.py path/to/client_secret.json",
            file=sys.stderr,
        )
        return 1

    flow = InstalledAppFlow.from_client_secrets_file(str(secret_path), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")

    if not creds.refresh_token:
        print(
            "Warning: Google did not return a refresh_token. "
            "Revoke previous access at https://myaccount.google.com/permissions and re-run.",
            file=sys.stderr,
        )
        return 1

    raw = json.loads(secret_path.read_text(encoding="utf-8"))
    info = raw.get("installed") or raw.get("web") or {}

    print("\n=== Copy these into GitHub Repo -> Settings -> Secrets -> Actions ===\n")
    print(f"YOUTUBE_CLIENT_ID={info.get('client_id', creds.client_id)}")
    print(f"YOUTUBE_CLIENT_SECRET={info.get('client_secret', creds.client_secret)}")
    print(f"YOUTUBE_REFRESH_TOKEN={creds.refresh_token}")
    print("\nKeep these values private. Do NOT commit client_secret.json to Git.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
