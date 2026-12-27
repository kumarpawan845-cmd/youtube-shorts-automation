"""One-time local helper to generate a YouTube Data API v3 OAuth2 refresh token.

Run this ONCE on your computer after downloading client_secret.json from Google Cloud Console:
    python scripts/get_youtube_token.py client_secret.json

If the browser shows "localhost refused to connect" (for example, in Colab, WSL,
Cloud Shell, or behind a firewall), use --manual mode instead:
    python scripts/get_youtube_token.py client_secret.json --manual

In --manual mode, open the printed Google URL in your browser, approve access,
and paste the full redirected http://localhost... URL from your browser address bar
back into THIS terminal (never paste it into chat).

Then copy the three printed values into GitHub Repo -> Settings -> Secrets -> Actions:
    YOUTUBE_CLIENT_ID
    YOUTUBE_CLIENT_SECRET
    YOUTUBE_REFRESH_TOKEN
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _detect_redirect_uri(raw: dict, port: int) -> str:
    """Pick a redirect URI matching either a Desktop ('installed') or Web ('web') client."""
    web_uris = (raw.get("web") or {}).get("redirect_uris") or []
    for uri in web_uris:
        if "localhost" in uri or "127.0.0.1" in uri:
            return uri
    return f"http://localhost:{port}/"


def _run_manual_flow(flow: InstalledAppFlow, redirect_uri: str):
    """Authorize without needing a local HTTP server (copy/paste redirect URL into terminal)."""
    flow.redirect_uri = redirect_uri
    auth_url, expected_state = flow.authorization_url(
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
    )
    print("\n1. Open this URL in your browser and approve access:\n")
    print(f"   {auth_url}\n")
    print(
        "2. After approving, your browser will redirect to a localhost URL "
        "(it is OK if the page says 'can't reach this page' / ERR_CONNECTION_REFUSED)."
    )
    print("3. Copy the FULL URL from your browser's address bar and paste it below:\n")
    pasted = input("Redirected URL: ").strip()
    if not pasted:
        raise ValueError("No URL pasted.")

    parsed = urlparse(pasted)
    params = parse_qs(parsed.query)
    if "error" in params:
        raise RuntimeError(f"Google returned OAuth error: {params['error'][0]}")

    code_list = params.get("code")
    if not code_list:
        raise ValueError(
            "Could not find 'code=' in the pasted URL. "
            "Make sure you copied the full URL from the browser address bar."
        )

    returned_state = (params.get("state") or [None])[0]
    if expected_state and returned_state and returned_state != expected_state:
        raise ValueError(
            "OAuth state mismatch. Make sure you used the URL printed by THIS run."
        )

    flow.fetch_token(code=code_list[0])
    return flow.credentials


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate a YouTube Data API v3 OAuth2 refresh token."
    )
    parser.add_argument(
        "client_secret",
        nargs="?",
        default="client_secret.json",
        help="Path to client_secret.json downloaded from Google Cloud Console.",
    )
    parser.add_argument(
        "--manual",
        action="store_true",
        help="Skip local server and paste the redirected localhost URL back into the terminal.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="Local port for OAuth redirect (default: 8080).",
    )
    args = parser.parse_args()

    secret_path = Path(args.client_secret)
    if not secret_path.exists():
        print(
            f"Error: {secret_path} not found.\n"
            "Download your OAuth 2.0 Desktop App credentials JSON from Google Cloud Console "
            "and pass its path:\n"
            "    python scripts/get_youtube_token.py path/to/client_secret.json",
            file=sys.stderr,
        )
        return 1

    raw = json.loads(secret_path.read_text(encoding="utf-8"))
    flow = InstalledAppFlow.from_client_secrets_file(str(secret_path), SCOPES)
    redirect_uri = _detect_redirect_uri(raw, args.port)

    if args.manual:
        creds = _run_manual_flow(flow, redirect_uri)
    else:
        print(
            f"Starting temporary local callback server on port {args.port}...\n"
            "Keep this terminal OPEN until Google redirects back.\n"
            "(If your browser shows 'localhost refused to connect', re-run with --manual.)\n"
        )
        try:
            creds = flow.run_local_server(
                host="localhost",
                port=args.port,
                prompt="consent",
                access_type="offline",
                include_granted_scopes="true",
            )
        except OSError as exc:
            print(
                f"\nCould not start local server on port {args.port} ({exc}).\n"
                "Switching to --manual mode (copy/paste redirect URL)...\n"
            )
            creds = _run_manual_flow(flow, redirect_uri)

    if not creds.refresh_token:
        print(
            "Warning: Google did not return a refresh_token. "
            "Revoke previous access at https://myaccount.google.com/permissions and re-run.",
            file=sys.stderr,
        )
        return 1

    info = raw.get("installed") or raw.get("web") or {}

    print("\n=== Copy these into GitHub Repo -> Settings -> Secrets -> Actions ===\n")
    print(f"YOUTUBE_CLIENT_ID={info.get('client_id', creds.client_id)}")
    print(f"YOUTUBE_CLIENT_SECRET={info.get('client_secret', creds.client_secret)}")
    print(f"YOUTUBE_REFRESH_TOKEN={creds.refresh_token}")
    print("\nKeep these values private. Do NOT commit client_secret.json to Git.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
