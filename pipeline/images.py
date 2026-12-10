"""Étape 3 : génération des illustrations style animé.

Par défaut : FLUX.1-schnell (licence Apache 2.0) sur Hugging Face, gratuit avec un HF_TOKEN.
Si le quota gratuit Hugging Face est épuisé, le bot bascule sur "local" : le même modèle FLUX.1-schnell
exécuté sur le processeur avec stable-diffusion.cpp (licence MIT), plus lent mais sans limite.
Options : "pollinations" (gratuit sans compte, mais basse qualité + filigrane) ou "replicate" (payant).
"""
from __future__ import annotations

import colorsys
import os
import random
import subprocess
import time
import urllib.parse
from pathlib import Path

import requests

from PIL import Image, ImageDraw, ImageFilter

from .replicate_utils import save_replicate_output


def generate_images(cfg: dict, concept: dict, out_dir: Path, mock: bool = False) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = cfg["images"].get("style_suffix", "")
    character = concept.get("character_description", "")
    provider = cfg["images"].get("provider", "huggingface")
    hf_client = None
    if provider == "huggingface" and not mock:
        from gradio_client import Client
        hf_client = Client(cfg["images"]["huggingface"].get("space", "black-forest-labs/FLUX.1-schnell"),
                           token=os.environ.get("HF_TOKEN") or None, verbose=False)
    scenes = list(concept["scene_prompts"])
    total = len(scenes)
    keep = _local_selection(cfg, 0, total, 0) if provider == "local" else None
    paths = []
    i = 0
    while i < total:
        if keep is not None and i not in keep:
            i += 1
            continue
        path = out_dir / f"scene_{i:02d}.png"
        prompt = ", ".join(p for p in (scenes[i], character, suffix) if p)
        print(f"  • scène {i + 1}/{total}", flush=True)
        if mock:
            _mock_image(path, i)
        elif provider == "huggingface":
            try:
                _hf_image(hf_client, cfg, prompt, path, seed=i)
            except QuotaExceeded as e:
                fallback = cfg["images"].get("fallback", "local")
                if not fallback:
                    raise
                print(f"    {e} → bascule sur « {fallback} » pour les scènes restantes", flush=True)
                provider = fallback
                if provider == "local":
                    keep = _local_selection(cfg, i, total, len(paths))
                continue  # reprend à cette scène avec le fournisseur de secours
        else:
            _render(provider, cfg, prompt, path, i)
        paths.append(path)
        i += 1
    return paths


def _local_selection(cfg: dict, start: int, total: int, done: int) -> set[int]:
    """Sur processeur, chaque image prend de longues minutes : on ne dessine que `max_images` images
    au total, réparties régulièrement dans l'histoire (le clip montre alors chaque image plus longtemps)."""
    budget = int(cfg["images"].get("local", {}).get("max_images", 0) or 0)
    remaining = list(range(start, total))
    if budget <= 0:
        return set(remaining)
    n = max(1, budget - done)
    if n >= len(remaining):
        return set(remaining)
    return {remaining[round(k * (len(remaining) - 1) / (n - 1))] if n > 1 else remaining[0] for k in range(n)}


class QuotaExceeded(RuntimeError):
    pass


def _render(provider: str, cfg: dict, prompt: str, path: Path, i: int) -> None:
    if provider == "local":
        _local_image(cfg, prompt, path, seed=i)
    elif provider == "pollinations":
        _pollinations_image(cfg, prompt, path, seed=i, first=(i == 0))
    elif provider == "replicate":
        _replicate_image(cfg, prompt, path)
    else:
        raise ValueError(f"Fournisseur d'images inconnu : {provider}")


def _hf_image(client, cfg: dict, prompt: str, path: Path, seed: int) -> None:
    hc = cfg["images"]["huggingface"]
    try:
        job = client.submit(
            prompt=prompt, seed=seed, randomize_seed=True,
            width=hc.get("width", 1344), height=hc.get("height", 768),
            num_inference_steps=hc.get("steps", 4), api_name="/infer",
        )
        result, _ = job.result(timeout=hc.get("timeout_seconds", 300))
    except TimeoutError as e:
        job.cancel()
        raise QuotaExceeded("Hugging Face ne répond pas (file d'attente trop longue).") from e
    except Exception as e:
        if "ZeroGPU" in str(e) or "quota" in str(e).lower():
            raise QuotaExceeded("Quota GPU gratuit Hugging Face épuisé pour aujourd'hui.") from e
        raise
    src = result.get("path") if isinstance(result, dict) else result
    Image.open(src).convert("RGB").save(path)


# Fichiers du modèle FLUX.1-schnell pour stable-diffusion.cpp (dépôt Hugging Face, fichier)
LOCAL_MODEL_FILES = {
    "diffusion": ("leejet/FLUX.1-schnell-gguf", "flux1-schnell-q4_0.gguf"),          # Apache 2.0
    "vae": ("Comfy-Org/Lumina_Image_2.0_Repackaged", "split_files/vae/ae.safetensors"),  # VAE FLUX, Apache 2.0
    "clip_l": ("comfyanonymous/flux_text_encoders", "clip_l.safetensors"),
    "t5xxl": ("city96/t5-v1_1-xxl-encoder-gguf", "t5-v1_1-xxl-encoder-Q4_K_M.gguf"),
}


def _local_model_paths(lc: dict) -> dict[str, Path]:
    """Télécharge (une seule fois) les fichiers du modèle et renvoie leurs chemins."""
    models_dir = Path(os.environ.get("FLUX_MODELS_DIR") or lc.get("models_dir") or "models/flux").expanduser()
    models_dir.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {os.environ['HF_TOKEN']}"} if os.environ.get("HF_TOKEN") else {}
    paths = {}
    for key, (repo, filename) in LOCAL_MODEL_FILES.items():
        dest = models_dir / Path(filename).name
        if not dest.exists():
            print(f"    téléchargement de {repo}/{filename}…")
            url = f"https://huggingface.co/{repo}/resolve/main/{filename}"
            tmp = dest.with_suffix(dest.suffix + ".part")
            with requests.get(url, headers=headers, stream=True, timeout=60) as resp:
                resp.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=8 << 20):
                        f.write(chunk)
            tmp.rename(dest)
        paths[key] = dest
    return paths


def _local_image(cfg: dict, prompt: str, path: Path, seed: int) -> None:
    lc = cfg["images"].get("local", {})
    sd_bin = os.environ.get("SDCPP_BIN") or lc.get("sd_cli") or "sd-cli"
    m = _local_model_paths(lc)
    threads = lc.get("threads") or os.cpu_count() or 4
    cmd = [sd_bin, "--diffusion-model", str(m["diffusion"]), "--vae", str(m["vae"]),
           "--clip_l", str(m["clip_l"]), "--t5xxl", str(m["t5xxl"]), "-p", prompt,
           "--cfg-scale", "1.0", "--sampling-method", "euler", "--steps", str(lc.get("steps", 4)),
           "-W", str(lc.get("width", 1024)), "-H", str(lc.get("height", 576)),
           "-s", str(random.randint(0, 2**31 - 1)), "-t", str(threads), "-o", str(path)]
    start = time.time()
    print(f"    génération sur le processeur ({lc.get('width', 1024)}×{lc.get('height', 576)})…", flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not path.exists():
        raise RuntimeError(f"stable-diffusion.cpp a échoué ({r.returncode}) :\n{(r.stdout + r.stderr)[-2000:]}")
    Image.open(path).convert("RGB").save(path)
    print(f"    image générée sur le processeur en {time.time() - start:.0f} s", flush=True)


def _pollinations_image(cfg: dict, prompt: str, path: Path, seed: int, first: bool) -> None:
    pc = cfg["images"].get("pollinations", {})
    if not first:
        time.sleep(pc.get("wait_seconds", 46))  # offre gratuite : 1 image / 45 s
    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt)
    for attempt in range(4):
        resp = requests.get(url, params={"width": 1344, "height": 768, "seed": seed}, timeout=180)
        if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("image"):
            path.write_bytes(resp.content)
            Image.open(path).convert("RGB").save(path, "PNG")
            return
        time.sleep(15 * (attempt + 1))
    raise RuntimeError(f"Pollinations a échoué ({resp.status_code}) : {resp.text[:300]}")


def _replicate_image(cfg: dict, prompt: str, path: Path) -> None:
    import replicate

    rc = cfg["images"]["replicate"]
    inputs = dict(rc.get("input", {}))
    inputs["prompt"] = prompt
    output = replicate.run(rc["model"], input=inputs)
    save_replicate_output(output, path)


def _mock_image(path: Path, seed: int) -> None:
    """Dégradé de couleurs + formes, pour tester sans API."""
    rnd = random.Random(seed)
    w, h = 1344, 768
    hue = rnd.random()
    top = tuple(int(c * 255) for c in colorsys.hsv_to_rgb(hue, 0.6, 0.9))
    bot = tuple(int(c * 255) for c in colorsys.hsv_to_rgb((hue + 0.3) % 1, 0.8, 0.3))
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        draw.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)))
    for _ in range(25):
        x, y, r = rnd.randint(0, w), rnd.randint(0, h), rnd.randint(10, 120)
        draw.ellipse([x - r, y - r, x + r, y + r], outline=(255, 255, 255), width=3)
    img.filter(ImageFilter.GaussianBlur(1)).save(path)
