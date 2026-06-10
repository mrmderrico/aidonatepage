#!/usr/bin/env python3
"""
AIDonatePage - YouTube Upload Script
Uploads rendered shorts to @aidonatepage with scheduled daily publishing.

First run: authenticate via browser (opens OAuth flow).
Subsequent runs: uses saved token automatically.

Run: python scripts/upload_youtube.py --dry-run   (preview schedule)
     python scripts/upload_youtube.py              (upload all pending)
     python scripts/upload_youtube.py --day 1      (upload one day)
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
OUTPUT_DIR = ROOT / "output"
DATA_FILE = ROOT / "data" / "day_lines.json"
STATE_FILE = ROOT / "data" / "upload_state.json"
CREDS_DIR = ROOT / "credentials"
CLIENT_SECRET = CREDS_DIR / "client_secret.json"
TOKEN_FILE = CREDS_DIR / "token.json"

SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube"]
PUBLISH_HOUR_UTC = 14   # 2 PM UTC — adjust to taste
DESCRIPTION = (
    "Yes, this is a donate page.\n\n"
    "Respect the hustle — Cash App below.\n\n"
    "#Shorts #AIDonatePage #CashApp"
)
CATEGORY_ID = "22"      # People & Blogs


def get_youtube():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CLIENT_SECRET.exists():
                sys.exit(
                    f"ERROR: {CLIENT_SECRET} not found.\n"
                    "Download OAuth 2.0 Desktop credentials from Google Cloud Console\n"
                    "(APIs & Services → Credentials → Create → OAuth client ID → Desktop app)\n"
                    "and save as credentials/client_secret.json"
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
            flow.redirect_uri = "http://localhost"
            auth_url, _ = flow.authorization_url(prompt="consent", access_type="offline")
            print(f"\nOpen this URL in your browser (sign in as makelifefair1@gmail.com):\n\n{auth_url}\n")
            print("After authorizing, the browser will try to redirect to http://localhost")
            print("It will fail (connection refused) — that's expected.")
            print("Copy the 'code=...' value from the URL bar and paste it here.")
            code = input("\nAuthorization code: ").strip()
            flow.fetch_token(code=code)
            creds = flow.credentials
        CREDS_DIR.mkdir(exist_ok=True)
        TOKEN_FILE.write_text(creds.to_json())

    return build("youtube", "v3", credentials=creds)


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"uploaded": {}}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, default=str))


def next_publish_time(state: dict) -> datetime:
    uploaded = state.get("uploaded", {})
    base = datetime.now(timezone.utc).replace(
        hour=PUBLISH_HOUR_UTC, minute=0, second=0, microsecond=0
    )
    if not uploaded:
        # Start tomorrow
        return base + timedelta(days=1)
    times = [datetime.fromisoformat(v["publish_at"]) for v in uploaded.values()]
    return max(times) + timedelta(days=1)


def delete_all_uploaded(youtube, state: dict) -> None:
    """Delete every previously uploaded video from YouTube and clear state."""
    uploaded = state.get("uploaded", {})
    if not uploaded:
        print("  Nothing to delete.")
        return
    for day_key, info in list(uploaded.items()):
        vid_id = info["video_id"]
        print(f"  deleting day {day_key} ({vid_id})...", end=" ")
        try:
            youtube.videos().delete(id=vid_id).execute()
            print("deleted")
        except Exception as e:
            print(f"WARN: {e}")


def upload_video(youtube, day: int, title: str, video_path: Path, publish_at: str) -> str:
    from googleapiclient.http import MediaFileUpload

    body = {
        "snippet": {
            "title": title[:100],
            "description": DESCRIPTION,
            "categoryId": CATEGORY_ID,
            "tags": [],
            "defaultLanguage": "en",
        },
        "status": {
            "privacyStatus": "private",   # auto-publishes at publishAt
            "publishAt": publish_at,
            "selfDeclaredMadeForKids": False,
            "madeForKids": False,
        },
    }

    media = MediaFileUpload(
        str(video_path), mimetype="video/mp4",
        resumable=True, chunksize=10 * 1024 * 1024
    )
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = req.next_chunk()
        if status:
            print(f"    {int(status.progress() * 100)}%", end="\r")

    vid_id = response["id"]
    print(f"  [day {day:03d}] uploaded → https://youtu.be/{vid_id}  publishes {publish_at}")
    return vid_id


def main():
    import argparse
    p = argparse.ArgumentParser(description="Upload AIDonatePage Shorts to YouTube")
    p.add_argument("--day", type=int, help="Upload only this day")
    p.add_argument("--dry-run", action="store_true", help="Show schedule, don't upload")
    p.add_argument("--delete-and-reset", action="store_true",
                   help="Delete all uploaded videos from YouTube and reset state for re-upload")
    args = p.parse_args()

    items = json.loads(DATA_FILE.read_text())
    state = load_state()
    uploaded = state.setdefault("uploaded", {})

    if args.delete_and_reset:
        youtube = get_youtube()
        delete_all_uploaded(youtube, state)
        state["uploaded"] = {}
        save_state(state)
        print("\nState reset. Run without --delete-and-reset to re-upload.")
        return

    if not args.dry_run:
        youtube = get_youtube()

    publish_time = next_publish_time(state)

    for item in items:
        day = item["day"]
        if args.day and day != args.day:
            continue
        if str(day) in uploaded:
            print(f"  day {day:03d} already uploaded, skipping")
            continue

        video_path = OUTPUT_DIR / f"day_{day:03d}.mp4"
        if not video_path.exists():
            print(f"  day {day:03d} video not found ({video_path.name}), skipping")
            continue

        title = item["line"].split(".")[0].strip()
        publish_at = publish_time.strftime("%Y-%m-%dT%H:%M:%S.000Z")

        if args.dry_run:
            print(f"  [dry-run] day {day:03d}: '{title}' → {publish_at}")
        else:
            vid_id = upload_video(youtube, day, title, video_path, publish_at)
            uploaded[str(day)] = {"video_id": vid_id, "publish_at": publish_at}
            save_state(state)

        publish_time += timedelta(days=1)

    print(f"\nNext scheduled: {publish_time.strftime('%Y-%m-%d %H:%M UTC')}")


if __name__ == "__main__":
    main()
