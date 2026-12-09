"""Étape 4 : montage du clip avec ffmpeg.

Chaque illustration devient un plan animé (zoom / travelling façon Ken Burns), les plans
sont enchaînés avec des transitions, puis on ajoute la musique, un visualiseur audio
et le titre en surimpression.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _run(cmd: list[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *cmd], check=True)


def audio_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(out.stdout.strip())


def find_font(cfg_font: str = "") -> str:
    if cfg_font and Path(cfg_font).exists():
        return cfg_font
    if shutil.which("fc-match"):
        out = subprocess.run(["fc-match", "-f", "%{file}", "DejaVu Sans:bold"],
                             capture_output=True, text=True)
        if out.returncode == 0 and Path(out.stdout.strip()).exists():
            return out.stdout.strip()
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/Library/Fonts/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if Path(p).exists():
            return p
    raise FileNotFoundError("Aucune police trouvée : renseignez video.font dans config.yaml")


# Mouvements de caméra (zoompan) ; N = nombre d'images du plan, Z = zoom max.
_MOVES = [
    # zoom avant centré
    ("min(1+(Z-1)*on/N,Z)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    # travelling gauche → droite
    ("Z", "(iw-iw/zoom)*on/N", "ih/2-(ih/zoom/2)"),
    # zoom arrière centré
    ("max(Z-(Z-1)*on/N,1)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    # travelling droite → gauche, légèrement vers le haut
    ("Z", "(iw-iw/zoom)*(1-on/N)", "(ih-ih/zoom)*(1-on/N)"),
]


def _scene_clip(img: Path, out: Path, seconds: float, idx: int, vc: dict) -> None:
    w, h, fps = vc["width"], vc["height"], vc["fps"]
    frames = int(round(seconds * fps))
    z, x, y = (s.replace("N", str(frames)).replace("Z", "1.18") for s in _MOVES[idx % len(_MOVES)])
    # On travaille en 2x pour un mouvement fluide (zoompan saccade en basse résolution)
    vf = (
        f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
        f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={fps},"
        f"settb=AVTB,format=yuv420p"
    )
    _run(["-i", str(img), "-vf", vf, "-frames:v", str(frames),
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", str(out)])


def _escape(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def build_video(cfg: dict, concept: dict, images: list[Path], audio: Path, work_dir: Path,
                out_path: Path) -> Path:
    vc = cfg["video"]
    duration = audio_duration(audio)
    n = len(images)
    t = float(vc.get("transition_seconds", 1.0))
    seg = duration / n
    clip_len = seg + t

    # 1) un plan animé par illustration
    clips = []
    for i, img in enumerate(images):
        clip = work_dir / f"clip_{i:02d}.mp4"
        print(f"  • plan {i + 1}/{n}")
        _scene_clip(img, clip, clip_len, i, vc)
        clips.append(clip)

    # 2) enchaînement avec transitions xfade
    slideshow = work_dir / "slideshow.mp4"
    if n == 1:
        shutil.copy(clips[0], slideshow)
    else:
        inputs = sum((["-i", str(c)] for c in clips), [])
        parts, prev = [], "[0:v]"
        for k in range(1, n):
            label = f"[v{k}]"
            parts.append(f"{prev}[{k}:v]xfade=transition={vc.get('transition', 'fade')}:"
                         f"duration={t}:offset={k * seg:.3f}{label}")
            prev = label
        _run([*inputs, "-filter_complex", ";".join(parts), "-map", prev,
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", str(slideshow)])

    # 3) musique + visualiseur + titre
    font = _escape(Path(find_font(vc.get("font", ""))))
    title_file = work_dir / "title.txt"
    title_file.write_text(concept["title"], encoding="utf-8")
    sub_file = work_dir / "subtitle.txt"
    sub_file.write_text(f"{concept.get('genre', '')}  •  Chanson originale IA", encoding="utf-8")
    d = float(vc.get("title_overlay_seconds", 6))
    alpha = f"if(lt(t,1),t,if(lt(t,{d - 1}),1,max(0,{d}-t)))"

    w, h, fps = vc["width"], vc["height"], vc["fps"]
    filters = []
    base = "[0:v]"
    if vc.get("visualizer", True):
        filters.append(
            f"[1:a]showwaves=s={w}x160:mode=cline:draw=full:scale=sqrt:rate={fps}:colors=0xFFFFFF,"
            f"format=rgba,colorkey=0x000000:0.05:0.0,colorchannelmixer=aa=0.85[wave]"
        )
        filters.append(f"[0:v][wave]overlay=0:H-h-30[bg]")
        base = "[bg]"
    filters.append(
        f"{base}drawtext=fontfile='{font}':textfile='{_escape(title_file)}':"
        f"fontsize={h // 12}:fontcolor=white:borderw=4:bordercolor=black@0.7:"
        f"x=(w-text_w)/2:y=h*0.38:alpha='{alpha}':enable='lt(t,{d})',"
        f"drawtext=fontfile='{font}':textfile='{_escape(sub_file)}':"
        f"fontsize={h // 32}:fontcolor=white:borderw=2:bordercolor=black@0.7:"
        f"x=(w-text_w)/2:y=h*0.38+{h // 10}:alpha='{alpha}':enable='lt(t,{d})',"
        f"fade=t=out:st={max(0, duration - 2):.2f}:d=2[vout]"
    )
    _run(["-i", str(slideshow), "-i", str(audio),
          "-filter_complex", ";".join(filters),
          "-map", "[vout]", "-map", "1:a",
          "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
          str(out_path)])
    return out_path


def build_thumbnail(cfg: dict, concept: dict, image: Path, out_path: Path) -> Path:
    """Miniature YouTube 1280x720 avec le titre."""
    W, H = 1280, 720
    img = Image.open(image).convert("RGB")
    scale = max(W / img.width, H / img.height)
    img = img.resize((int(img.width * scale) + 1, int(img.height * scale) + 1), Image.LANCZOS)
    left, top = (img.width - W) // 2, (img.height - H) // 2
    img = img.crop((left, top, left + W, top + H))

    # dégradé sombre en bas pour la lisibilité
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for y in range(H // 2, H):
        od.line([(0, y), (W, y)], fill=(0, 0, 0, int(200 * (y - H / 2) / (H / 2))))
    img = Image.alpha_composite(img.convert("RGBA"), overlay)

    draw = ImageDraw.Draw(img)
    font_path = find_font(cfg["video"].get("font", ""))
    title = concept["title"]
    size = 110
    font = ImageFont.truetype(font_path, size)
    while draw.textlength(title, font=font) > W - 80 and size > 40:
        size -= 6
        font = ImageFont.truetype(font_path, size)
    tw = draw.textlength(title, font=font)
    draw.text(((W - tw) / 2, H - size - 70), title, font=font, fill="white",
              stroke_width=6, stroke_fill="black")
    img.convert("RGB").save(out_path, "JPEG", quality=90)
    return out_path
