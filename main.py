"""Génère une chanson originale + un clip animé, puis le publie sur YouTube.

Exemples :
    python main.py                  # pipeline complet (concept → musique → images → clip → YouTube)
    python main.py --no-upload      # tout sauf la publication (pour vérifier le résultat)
    python main.py --mock --no-upload   # test hors ligne, sans aucune clé API
"""
from __future__ import annotations

import argparse
import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import yaml

from pipeline.concept import generate_concept, mock_concept
from pipeline.images import generate_images
from pipeline.music import generate_music
from pipeline.video import build_thumbnail, build_video

ROOT = Path(__file__).parent
HISTORY = ROOT / "history.json"


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()[:40] or "video"


def check_env(cfg: dict, args) -> None:
    if args.mock:
        return
    needed = []
    if cfg["claude"].get("provider", "claude_code") == "api":
        needed.append("ANTHROPIC_API_KEY")
    else:
        if os.environ.get("ANTHROPIC_API_KEY"):
            print("  ! ANTHROPIC_API_KEY ignorée : le concept passe par votre abonnement Claude (Claude Code).")
        if os.environ.get("GITHUB_ACTIONS") and not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
            needed.append("CLAUDE_CODE_OAUTH_TOKEN")
    if cfg["music"]["provider"] == "elevenlabs":
        needed.append("ELEVENLABS_API_KEY")
    if "replicate" in (cfg["music"]["provider"], cfg["images"]["provider"]):
        needed.append("REPLICATE_API_TOKEN")
    if "huggingface" == cfg["images"]["provider"] or cfg["music"]["provider"] == "acestep":
        if not os.environ.get("HF_TOKEN"):
            print("  ! HF_TOKEN absent : quota Hugging Face anonyme, très limité.")
    if not args.no_upload:
        needed += ["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"]
    missing = sorted({k for k in needed if not os.environ.get(k)})
    if missing:
        raise SystemExit(f"Variables d'environnement manquantes : {', '.join(missing)} (voir .env.example)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=str(ROOT / "config.yaml"))
    parser.add_argument("--no-upload", action="store_true", help="ne pas publier sur YouTube")
    parser.add_argument("--mock", action="store_true", help="données factices, aucun appel API")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    check_env(cfg, args)

    history = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []

    print("1/5 Concept de la chanson (Claude)…")
    concept = mock_concept(cfg) if args.mock else generate_concept(cfg, [h["title"] for h in history])
    print(f"  → « {concept['title']} » ({concept['genre']})")

    run_dir = ROOT / "output" / f"{datetime.now():%Y%m%d-%H%M%S}-{slugify(concept['title'])}"
    work = run_dir / "work"
    work.mkdir(parents=True)
    (run_dir / "concept.json").write_text(json.dumps(concept, ensure_ascii=False, indent=2), encoding="utf-8")

    print("2/5 Génération de la musique…")
    audio = generate_music(cfg, concept, run_dir / "song.mp3", mock=args.mock)

    print("3/5 Génération des illustrations…")
    images = generate_images(cfg, concept, run_dir / "images", mock=args.mock)

    print("4/5 Montage du clip…")
    video = build_video(cfg, concept, images, audio, work, run_dir / "clip.mp4")
    thumb = build_thumbnail(cfg, concept, images[len(images) // 2], run_dir / "thumbnail.jpg")
    print(f"  → {video}")

    video_id = None
    if args.no_upload:
        print("5/5 Publication ignorée (--no-upload).")
    else:
        from pipeline.youtube import upload_video

        print("5/5 Publication sur YouTube…")
        video_id = upload_video(cfg, concept, video, thumb)
        print(f"  → https://youtu.be/{video_id}")

    if not args.mock:
        history.append({"date": datetime.now().isoformat(timespec="seconds"),
                        "title": concept["title"], "genre": concept["genre"], "youtube_id": video_id})
        HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Terminé ✔")


if __name__ == "__main__":
    main()
