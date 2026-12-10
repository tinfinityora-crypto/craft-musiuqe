"""Étape 2 : génération de la musique.

Par défaut : ACE-Step v1.5 (open source, licence MIT : usage commercial autorisé), exécuté
gratuitement EN LOCAL sur le processeur de la machine (GitHub Actions), sans dépendre d'un service en ligne.
Autres options : "acestep" (via le Space Hugging Face officiel), ElevenLabs ou Replicate (payants).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import requests

from .replicate_utils import save_replicate_output

ELEVENLABS_MUSIC_URL = "https://api.elevenlabs.io/v1/music"


def generate_music(cfg: dict, concept: dict, out_path: Path, mock: bool = False) -> Path:
    duration = int(cfg["music"]["duration_seconds"])
    if mock:
        return _mock_music(out_path, duration)

    provider = cfg["music"]["provider"]
    if provider == "acestep_local":
        return _acestep_local(cfg, concept, out_path, duration)
    if provider == "acestep":
        return _acestep(cfg, concept, out_path, duration)
    if provider == "elevenlabs":
        return _elevenlabs(cfg, concept, out_path, duration)
    if provider == "replicate":
        return _replicate(cfg, concept, out_path, duration)
    raise ValueError(f"Fournisseur de musique inconnu : {provider}")


# Langue des paroles (config) → code de langue d'ACE-Step
_LANG_CODES = {"français": "fr", "francais": "fr", "anglais": "en", "japonais": "ja",
               "espagnol": "es", "coréen": "ko", "allemand": "de", "italien": "it"}


def _acestep_local(cfg: dict, concept: dict, out_path: Path, duration: int) -> Path:
    ac = cfg["music"].get("acestep_local", {})
    ace_dir = os.environ.get("ACESTEP_DIR") or ac.get("dir", "")
    if not ace_dir or not Path(ace_dir, "acestep").is_dir():
        raise RuntimeError("ACE-Step introuvable : définissez ACESTEP_DIR (dossier du dépôt ACE-Step-1.5).")
    lyrics = concept.get("lyrics", "").strip() or "[Instrumental]"
    lang = _LANG_CODES.get(str(concept.get("lyrics_language", "")).lower(), "unknown")
    spec = {"caption": concept["music_prompt"], "lyrics": lyrics, "language": lang,
            "duration": duration, "model": ac.get("model", "acestep-v15-turbo"),
            "steps": ac.get("steps", 8)}
    spec_path = out_path.with_suffix(".ace.json")
    spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    script = Path(__file__).resolve().parent.parent / "tools" / "ace_generate.py"
    # Processus séparé : les ~14 Go de mémoire du modèle sont libérés juste après.
    # ACE-Step peut avoir son propre environnement Python (ACESTEP_PYTHON) pour éviter les conflits de versions.
    python = os.environ.get("ACESTEP_PYTHON") or ac.get("python") or sys.executable
    subprocess.run([python, str(script), ace_dir, str(spec_path), str(out_path)], check=True)
    return out_path


def _acestep(cfg: dict, concept: dict, out_path: Path, duration: int) -> Path:
    from gradio_client import Client

    ac = cfg["music"]["acestep"]
    lyrics = concept.get("lyrics", "").strip()
    lang = _LANG_CODES.get(str(concept.get("lyrics_language", "")).lower(), "unknown")
    if not lyrics:
        lyrics, lang = "[Instrumental]", "unknown"

    spaces = ac.get("spaces") or [ac.get("space", "ACE-Music/Ace-Step-v1.5")]
    errors = []
    for space in spaces:  # copies publiques du même modèle : on passe à la suivante si l'une est en panne
        print(f"  • ACE-Step via {space}")
        try:
            client = Client(space, token=os.environ.get("HF_TOKEN") or None, verbose=False)
            result = _acestep_call(client, ac, concept, lyrics, lang, duration)
            src = result[0] or (result[8][0] if result[8] else None)
            if not src:
                raise RuntimeError(f"aucun audio renvoyé : {result[10]}")
            shutil.copy(src, out_path)
            return out_path
        except Exception as e:
            msg = str(e)
            if "ZeroGPU" in msg or "quota" in msg.lower():
                raise RuntimeError(
                    "Quota GPU gratuit Hugging Face épuisé pour aujourd'hui. Vérifiez le HF_TOKEN, "
                    "réessayez plus tard, ou réglez music.acestep.model sur 'acestep-v15-turbo'."
                ) from e
            print(f"    ! échec : {msg[:200]}")
            errors.append(f"{space}: {msg[:200]}")
    raise RuntimeError("Aucun service ACE-Step disponible :\n" + "\n".join(errors))


def _acestep_call(client, ac: dict, concept: dict, lyrics: str, lang: str, duration: int):
    return client.predict(
        selected_model=ac.get("model", "acestep-v15-xl-turbo"),
        generation_mode="custom",
        simple_query_input="",
        simple_vocal_language=lang,
        param_4=concept["music_prompt"],   # description du style
        param_5=lyrics,                    # paroles
        param_9=lang,                      # langue du chant
        param_14=None,                     # pas d'audio de référence
        param_15=float(duration),          # durée (s)
        param_16=1,                        # 1 seule version
        param_17=None,
        param_18="",
        param_47=None,
        param_30="mp3",
        api_name="/generation_wrapper",
    )


def _elevenlabs(cfg: dict, concept: dict, out_path: Path, duration: int) -> Path:
    api_key = os.environ["ELEVENLABS_API_KEY"]
    ec = cfg["music"]["elevenlabs"]
    lyrics = concept.get("lyrics", "").strip()

    prompt = concept["music_prompt"]
    body: dict = {
        "model_id": ec.get("model_id", "music_v1"),
        "music_length_ms": max(10_000, min(duration * 1000, 300_000)),
    }
    if lyrics:
        prompt += f"\n\nLyrics:\n{lyrics}"
    else:
        body["force_instrumental"] = True
    body["prompt"] = prompt

    resp = requests.post(
        ELEVENLABS_MUSIC_URL,
        headers={"xi-api-key": api_key},
        params={"output_format": ec.get("output_format", "mp3_44100_192")},
        json=body,
        timeout=600,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"ElevenLabs Music a échoué ({resp.status_code}) : {resp.text[:500]}")
    out_path.write_bytes(resp.content)
    return out_path


def _replicate(cfg: dict, concept: dict, out_path: Path, duration: int) -> Path:
    import replicate

    rc = cfg["music"]["replicate"]
    inputs = dict(rc.get("input", {}))
    inputs["prompt"] = concept["music_prompt"]
    inputs["duration"] = duration
    output = replicate.run(rc["model"], input=inputs)
    return save_replicate_output(output, out_path)


def _mock_music(out_path: Path, duration: int) -> Path:
    """Petite boucle synthétique (accords) pour tester sans API."""
    out_path = out_path.with_suffix(".mp3")
    expr = (
        "0.25*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*2*t))"
        "+0.2*sin(2*PI*277.18*t)+0.2*sin(2*PI*329.63*t)"
        "+0.15*sin(2*PI*55*t)*gt(mod(t,0.5),0.25)"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", f"aevalsrc='{expr}':s=44100:d={duration}",
         "-ac", "2", "-b:a", "192k", str(out_path)],
        check=True,
    )
    return out_path
