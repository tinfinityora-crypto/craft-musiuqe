"""Étape 5 : publication sur YouTube (API YouTube Data v3)."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
]


def _client():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
        scopes=SCOPES,
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def _publish_at(yc: dict) -> str | None:
    """Heure de publication programmée (RFC 3339, UTC) ou None."""
    hhmm = (yc.get("publish_at_time") or "").strip()
    if not hhmm:
        return None
    tz = ZoneInfo(yc.get("timezone", "UTC"))
    now = datetime.now(tz)
    h, m = map(int, hhmm.split(":"))
    when = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if when <= now + timedelta(minutes=15):
        when += timedelta(days=1)
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_description(concept: dict) -> str:
    parts = [concept["youtube_description"].strip()]
    if concept.get("lyrics", "").strip():
        parts.append("🎤 Paroles :\n" + concept["lyrics"].strip())
    parts.append("⚠️ Musique, paroles et images générées par intelligence artificielle. "
                 "Personnages et histoire 100 % originaux.")
    tags = " ".join("#" + t.replace(" ", "") for t in concept.get("tags", [])[:3])
    if tags:
        parts.append(tags)
    return "\n\n".join(parts)[:5000]


def upload_video(cfg: dict, concept: dict, video: Path, thumbnail: Path | None) -> str:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    yc = cfg["youtube"]
    yt = _client()

    tags, total = [], 0
    for t in [*concept.get("tags", []), *yc.get("default_tags", [])]:
        if t in tags or total + len(t) > 450:  # YouTube : 500 caractères max au total
            continue
        tags.append(t)
        total += len(t) + 1

    status = {
        "privacyStatus": yc.get("privacy_status", "private"),
        "selfDeclaredMadeForKids": bool(yc.get("made_for_kids", False)),
        "containsSyntheticMedia": bool(yc.get("contains_synthetic_media", True)),
    }
    publish_at = _publish_at(yc)
    if publish_at:
        status["privacyStatus"] = "private"  # obligatoire pour une publication programmée
        status["publishAt"] = publish_at

    body = {
        "snippet": {
            "title": concept["youtube_title"],
            "description": build_description(concept),
            "tags": tags,
            "categoryId": str(yc.get("category_id", "10")),
            "defaultLanguage": cfg.get("language", "fr"),
        },
        "status": status,
    }

    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        progress, response = request.next_chunk()
        if progress:
            print(f"  • envoi {int(progress.progress() * 100)} %")
    video_id = response["id"]

    if thumbnail and thumbnail.exists():
        try:
            yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(thumbnail))).execute()
        except HttpError as e:
            # Les miniatures personnalisées exigent une chaîne vérifiée (par téléphone)
            print(f"  ! miniature non appliquée : {e}")

    if yc.get("playlist_id"):
        yt.playlistItems().insert(part="snippet", body={"snippet": {
            "playlistId": yc["playlist_id"],
            "resourceId": {"kind": "youtube#video", "videoId": video_id},
        }}).execute()

    if publish_at:
        print(f"  • publication programmée : {publish_at} (UTC)")
    return video_id
