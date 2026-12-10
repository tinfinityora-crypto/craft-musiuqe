"""Génère une chanson avec ACE-Step 1.5 en local, sur processeur (sans carte graphique).

Lancé dans un processus séparé par pipeline/music.py pour que la mémoire (≈14 Go)
soit libérée dès la chanson terminée.

    python tools/ace_generate.py <dossier ACE-Step-1.5> <entrée.json> <sortie.mp3>

entrée.json : {"caption", "lyrics", "language", "duration", "model", "steps"}
"""
import json
import os
import shutil
import sys
import time


def main() -> None:
    ace_dir, spec_path, out_path = sys.argv[1:4]
    spec = json.load(open(spec_path, encoding="utf-8"))
    sys.path.insert(0, ace_dir)

    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationConfig, GenerationParams, generate_music

    t0 = time.time()
    handler = AceStepHandler()
    msg, ok = handler.initialize_service(
        project_root=ace_dir,
        config_path=spec.get("model", "acestep-v15-turbo"),
        device="cpu",
        prefer_source="huggingface",
    )
    if not ok:
        sys.exit(f"Initialisation d'ACE-Step impossible : {msg}")
    # Décodage audio par petits morceaux : évite de dépasser la mémoire de la machine
    chunk = int(os.environ.get("ACESTEP_VAE_CHUNK", "48"))
    handler._get_auto_decode_chunk_size = lambda *a, **k: chunk
    print(f"  • modèle chargé en {time.time() - t0:.0f} s", flush=True)

    params = GenerationParams(
        caption=spec["caption"][:500],
        lyrics=spec["lyrics"][:4000],
        instrumental=spec["lyrics"].strip() in ("", "[Instrumental]"),
        vocal_language=spec.get("language", "unknown"),
        duration=float(spec["duration"]),
        thinking=False,          # sans le modèle de langage annexe : plus léger
        inference_steps=int(spec.get("steps", 8)),
        shift=3.0,
    )
    config = GenerationConfig(batch_size=1, audio_format="mp3")
    out_dir = os.path.join(os.path.dirname(os.path.abspath(out_path)), "ace_tmp")
    t1 = time.time()
    result = generate_music(handler, None, params, config, save_dir=out_dir)
    if not result.success or not result.audios:
        sys.exit(f"ACE-Step a échoué : {result.error}")
    shutil.move(result.audios[0]["path"], out_path)
    shutil.rmtree(out_dir, ignore_errors=True)
    print(f"  • chanson générée en {time.time() - t1:.0f} s", flush=True)


if __name__ == "__main__":
    main()
