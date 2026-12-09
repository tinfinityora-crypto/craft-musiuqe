"""Étape 1 : Claude (via votre abonnement, avec Claude Code) imagine la chanson (titre, style musical, paroles, scènes du clip, métadonnées YouTube)."""
from __future__ import annotations

import json
import os
import random
import shutil
import subprocess

SYSTEM_PROMPT = """Tu es le directeur artistique d'une chaîne YouTube qui publie des chansons originales \
générées par IA, accompagnées d'un clip au style animé japonais.

Règles impératives (droits d'auteur et règles YouTube) :
- Tout doit être ORIGINAL : personnages, univers et paroles inventés.
- Ne cite jamais un anime, un manga, un studio, un personnage, un artiste ou une chanson existants \
(ni dans les prompts, ni dans le titre, ni dans les tags, ni sous la forme "dans le style de ...").
- Pas de contenu sexualisé, pas de personnages d'apparence mineure dans des situations ambiguës, pas de violence graphique.
- Le prompt musical décrit genre, tempo (BPM), tonalité émotionnelle, instruments et type de voix — sans nom d'artiste.
- Les prompts d'images sont en anglais, décrivent UNE scène chacun, et répètent la même description physique \
du ou des personnages principaux pour garder une cohérence visuelle d'une scène à l'autre.
- Les scènes suivent la progression de la chanson (intro, couplet, refrain, pont, final).
- La description YouTube précise clairement que la musique et les images sont générées par IA."""

CONCEPT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "Titre de la chanson (court, accrocheur)"},
        "youtube_title": {"type": "string", "description": "Titre de la vidéo YouTube, 100 caractères max"},
        "story": {"type": "string", "description": "Résumé de l'histoire du clip en 2-3 phrases"},
        "character_description": {"type": "string", "description": "Description physique du personnage principal, en anglais"},
        "music_prompt": {"type": "string", "description": "Prompt musical en anglais, 400 caractères max"},
        "lyrics": {"type": "string", "description": "Paroles avec [Verse]/[Chorus]..., ou chaîne vide si instrumental"},
        "scene_prompts": {"type": "array", "items": {"type": "string"}},
        "youtube_description": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "title", "youtube_title", "story", "character_description", "music_prompt",
        "lyrics", "scene_prompts", "youtube_description", "tags",
    ],
    "additionalProperties": False,
}


def generate_concept(cfg: dict, history: list[str]) -> dict:
    genre = random.choice(cfg["genres"])
    n_scenes = cfg["images"]["count"]
    langs = cfg["lyrics_language"]
    lyrics_lang = random.choice(langs) if isinstance(langs, list) else langs
    lyrics_rule = (
        "La chanson est instrumentale : laisse 'lyrics' vide."
        if lyrics_lang.lower() == "aucune"
        else f"Écris des paroles en {lyrics_lang} (2 couplets, refrain, pont ; 900 caractères max)."
    )
    recent = "\n".join(f"- {t}" for t in history[-30:]) or "(aucune)"

    user_prompt = f"""Crée le concept de la prochaine vidéo.

Thème de la chaîne : {cfg['theme']}
Genre musical imposé : {genre}
Durée de la chanson : environ {cfg['music']['duration_seconds']} secondes
{lyrics_rule}
Nombre de scènes du clip : exactement {n_scenes}
Langue du titre YouTube, de la description et des tags : {cfg['language']}

Chansons déjà publiées (ne répète ni le titre ni l'idée) :
{recent}"""

    provider = cfg["claude"].get("provider", "claude_code")
    if provider == "claude_code":
        concept = _via_claude_code(cfg, user_prompt)
    elif provider == "api":
        concept = _via_api(cfg, user_prompt)
    else:
        raise ValueError(f"claude.provider inconnu : {provider}")
    concept["genre"] = genre
    concept["lyrics_language"] = lyrics_lang

    scenes = concept["scene_prompts"]
    if len(scenes) < 2:
        raise RuntimeError(f"Claude n'a renvoyé que {len(scenes)} scène(s).")
    concept["scene_prompts"] = scenes[:n_scenes]
    concept["youtube_title"] = concept["youtube_title"][:100]
    return concept


def _via_claude_code(cfg: dict, user_prompt: str) -> dict:
    """Passe par Claude Code en mode non interactif : inclus dans l'abonnement Claude (Pro/Max).

    Authentification : `claude setup-token` → variable CLAUDE_CODE_OAUTH_TOKEN (ou `claude` déjà connecté).
    """
    if not shutil.which("claude"):
        raise RuntimeError("Commande `claude` introuvable : npm install -g @anthropic-ai/claude-code")
    env = dict(os.environ)
    # Une clé API serait prioritaire sur l'abonnement et ferait payer l'API : on la retire.
    env.pop("ANTHROPIC_API_KEY", None)
    cmd = [
        "claude", "-p", user_prompt,
        "--output-format", "json",
        "--json-schema", json.dumps(CONCEPT_SCHEMA),
        "--system-prompt", SYSTEM_PROMPT,
        "--tools", "",
        "--max-turns", "3",
        "--no-session-persistence",
    ]
    if cfg["claude"].get("model"):
        cmd += ["--model", cfg["claude"]["model"]]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=900)
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"Claude Code a échoué (code {proc.returncode}) : "
                           f"{(proc.stderr or proc.stdout)[-1500:]}")
    if out.get("is_error") or not out.get("structured_output"):
        raise RuntimeError(f"Claude Code n'a pas renvoyé de concept : {str(out.get('result'))[:1500]}")
    return out["structured_output"]


def _via_api(cfg: dict, user_prompt: str) -> dict:
    """Option : API Claude (facturée à part de l'abonnement)."""
    import anthropic

    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=cfg["claude"].get("api_model", "claude-opus-5-5"),
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # relance automatiquement sur un autre modèle en cas de refus
        thinking={"type": "adaptive"},
        output_config={
            "effort": cfg["claude"].get("effort", "medium"),
            "format": {"type": "json_schema", "schema": CONCEPT_SCHEMA},
        },
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Claude a refusé la demande : {response.stop_details}")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Réponse de Claude tronquée (max_tokens atteint).")
    return json.loads(next(b.text for b in response.content if b.type == "text"))


def mock_concept(cfg: dict) -> dict:
    """Concept factice pour tester le pipeline sans clé API."""
    n = cfg["images"]["count"]
    return {
        "title": "Étoiles de Néon",
        "youtube_title": "Étoiles de Néon — J-pop originale (Musique IA) | Anime MV",
        "story": "Une jeune pilote traverse une ville futuriste à la recherche d'une étoile perdue.",
        "character_description": "young woman pilot, short silver hair, red scarf, blue flight jacket",
        "music_prompt": "energetic j-pop, 160 bpm, bright synths, electric guitar, female vocals",
        "lyrics": "[Couplet]\nSous les néons de la ville...\n[Refrain]\nVole, vole vers le ciel",
        "scene_prompts": [f"scene {i + 1}" for i in range(n)],
        "youtube_description": "Chanson originale et clip générés par IA.",
        "tags": ["anime", "jpop"],
        "genre": cfg["genres"][0],
        "lyrics_language": "français",
    }
