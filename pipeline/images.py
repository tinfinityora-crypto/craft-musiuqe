"""Étape 3 : génération des illustrations style animé.

Par défaut : FLUX.1-schnell (licence Apache 2.0) sur Hugging Face, gratuit avec un HF_TOKEN.
Options : "pollinations" (gratuit sans compte, mais basse qualité + filigrane) ou "replicate" (payant).
"""
from __future__ import annotations

import colorsys
import os
import random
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
    paths = []
    for i, scene in enumerate(concept["scene_prompts"]):
        path = out_dir / f"scene_{i:02d}.png"
        prompt = ", ".join(p for p in (scene, character, suffix) if p)
        print(f"  • scène {i + 1}/{len(concept['scene_prompts'])}")
        if mock:
            _mock_image(path, i)
        elif provider == "huggingface":
            _hf_image(hf_client, cfg, prompt, path, seed=i)
        elif provider == "pollinations":
            _pollinations_image(cfg, prompt, path, seed=i, first=(i == 0))
        elif provider == "replicate":
            _replicate_image(cfg, prompt, path)
        else:
            raise ValueError(f"Fournisseur d'images inconnu : {provider}")
        paths.append(path)
    return paths


def _hf_image(client, cfg: dict, prompt: str, path: Path, seed: int) -> None:
    hc = cfg["images"]["huggingface"]
    try:
        result, _ = client.predict(
            prompt=prompt, seed=seed, randomize_seed=True,
            width=hc.get("width", 1344), height=hc.get("height", 768),
            num_inference_steps=hc.get("steps", 4), api_name="/infer",
        )
    except Exception as e:
        if "ZeroGPU" in str(e) or "quota" in str(e).lower():
            raise RuntimeError("Quota GPU gratuit Hugging Face épuisé pour aujourd'hui "
                               "(ajoutez un HF_TOKEN ou réessayez demain).") from e
        raise
    src = result.get("path") if isinstance(result, dict) else result
    Image.open(src).convert("RGB").save(path)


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
