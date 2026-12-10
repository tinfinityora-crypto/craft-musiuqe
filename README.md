# 🎵 Anime Music Bot : chansons + clips animés publiés automatiquement sur YouTube

À chaque exécution, le bot :

1. **Imagine une chanson originale** avec Claude, via votre abonnement : titre, genre, paroles, histoire, personnage, 8 scènes, description et tags YouTube. Il lit l'historique pour ne pas se répéter.
2. **Compose une chanson chantée** avec **ACE-Step v1.5**, un modèle open source sous licence MIT qui autorise l'usage commercial. Le modèle tourne **directement sur la machine gratuite de GitHub**, sans carte graphique ni service en ligne : il faut environ 8 minutes pour une chanson de 2 min 30.
3. **Dessine les scènes** en style animé avec **FLUX.1-schnell** (licence Apache 2.0), gratuitement sur Hugging Face, en gardant le même personnage d'une scène à l'autre. Si le quota gratuit Hugging Face est épuisé, le même modèle tourne directement sur le processeur de la machine GitHub grâce à stable-diffusion.cpp (licence MIT). C'est plus lent, mais il n'y a aucune limite.
4. **Monte le clip** avec ffmpeg en 1080p : zooms et travellings sur chaque illustration, transitions, visualiseur audio, titre en ouverture, fondu final et miniature 1280×720.
5. **Publie sur YouTube** avec titre, description, paroles et tags. La vidéo est déclarée comme contenu généré par IA. La publication peut être immédiate ou programmée, avec une playlist en option.

Le tout tourne **automatiquement chaque jour** grâce à GitHub Actions, sans serveur.

💶 **Seul coût : votre abonnement Claude (Pro ou Max).** Claude passe par Claude Code connecté à votre abonnement, et tout le reste est gratuit : Hugging Face, GitHub Actions et YouTube.

```
main.py                 → orchestrateur (concept → musique → images → clip → YouTube)
config.yaml             → tous les réglages (genres, durée, nb de scènes, confidentialité…)
youtube_auth.py         → autorisation YouTube, à lancer une seule fois sur votre PC
pipeline/concept.py     → Claude (Claude Code + abonnement)
pipeline/music.py       → ACE-Step en local (gratuit) / ElevenLabs / Replicate
tools/ace_generate.py   → génération ACE-Step sur processeur
pipeline/images.py      → FLUX sur Hugging Face (gratuit), secours sur processeur / Pollinations / Replicate
pipeline/video.py       → montage ffmpeg + miniature
pipeline/youtube.py     → upload YouTube Data API v3
.github/workflows/publish.yml → exécution planifiée
```

---

## 1. Les accès nécessaires

| Service | Usage | Où l'obtenir | Coût |
|---|---|---|---|
| Claude (votre abonnement Pro/Max) | concept, paroles, scènes | sur votre ordinateur : `npm install -g @anthropic-ai/claude-code`, puis `claude setup-token`. Copiez le jeton affiché, c'est votre `CLAUDE_CODE_OAUTH_TOKEN` | inclus dans l'abonnement |
| Hugging Face | images (FLUX) + téléchargement du modèle de musique | huggingface.co → compte gratuit → Settings → Access Tokens → jeton **Read** (`HF_TOKEN`) | **gratuit** (quota GPU quotidien) |
| YouTube | publication | voir étape 2 | gratuit |
| GitHub Actions | exécution quotidienne | dépôt GitHub **public** (machine de 16 Go de mémoire, minutes illimitées) | gratuit, environ 20 min par vidéo |

> ⚠️ Gardez le dépôt **public**. Les dépôts privés ont une machine plus petite (7 Go), insuffisante pour le modèle de musique, qui a besoin d'environ 14 Go. Vos secrets restent invisibles même si le dépôt est public.

> N'ajoutez **pas** de `ANTHROPIC_API_KEY` : une clé API ferait payer l'API Claude en plus de l'abonnement. Le bot la retire de toute façon avant d'appeler Claude Code.
> Chaque vidéo consomme un peu de votre quota d'utilisation Claude (environ une conversation).

Copiez `.env.example` en `.env` et remplissez-le pour un usage local.

## 2. Autoriser la publication sur votre chaîne YouTube (une seule fois)

1. Allez sur **console.cloud.google.com** et créez un projet.
2. Ouvrez *API et services → Bibliothèque* et activez **YouTube Data API v3**.
3. Dans *Écran de consentement OAuth*, choisissez le type **Externe**, ajoutez votre adresse comme *utilisateur test*, puis **publiez l'application** (« En production »). Si l'application reste en mode test, le jeton expire au bout de 7 jours.
4. Dans *Identifiants → Créer → ID client OAuth*, choisissez le type **Application de bureau** et téléchargez le JSON sous le nom `client_secret.json`.
5. Sur votre ordinateur :
   ```bash
   pip install -r requirements.txt
   python youtube_auth.py client_secret.json
   ```
   Connectez-vous avec le compte de la chaîne, puis copiez les 3 valeurs affichées (`YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`).

> ⚠️ **Important** : tant que votre projet Google n'a pas passé l'**audit de l'API YouTube**, toutes les vidéos envoyées par l'API sont **bloquées en privé** par YouTube. Pour publier en public automatiquement, remplissez le formulaire *YouTube API Services – Audit and Quota Extension*, qui est gratuit et prend généralement quelques semaines. En attendant, le bot envoie les vidéos en privé et vous les passez en public à la main.
>
> Le quota gratuit (10 000 unités/jour) permet environ 6 envois par jour.
>
> Les miniatures personnalisées exigent une chaîne **vérifiée par téléphone** (youtube.com/verify).

## 3. Tester en local

```bash
pip install -r requirements.txt          # + ffmpeg et Claude Code installés sur la machine
python main.py --mock --no-upload        # test hors-ligne, sans clé (vidéo factice)
python main.py --no-upload               # vraie génération, sans publier
python main.py                           # génération + publication
```

Les fichiers produits se trouvent dans `output/<date>-<titre>/` : `clip.mp4`, `thumbnail.jpg`, `song.mp3`, `images/` et `concept.json`.

## 4. Automatiser avec GitHub Actions

1. Créez un dépôt GitHub (privé de préférence) et poussez-y ce dossier.
2. Dans *Settings → Secrets and variables → Actions*, ajoutez ces 5 secrets : `CLAUDE_CODE_OAUTH_TOKEN`, `HF_TOKEN`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET` et `YT_REFRESH_TOKEN`.
3. Dans l'onglet **Actions**, ouvrez « Publier une chanson animée » et cliquez sur **Run workflow**. Faites un premier essai en cochant « Générer sans publier » : la vidéo est téléchargeable dans les *artifacts* du run.
4. Ensuite, le bot tourne tout seul chaque jour. Pour changer la fréquence, modifiez la ligne `cron` dans `.github/workflows/publish.yml` : `"47 15 * * 1,4"` correspond au lundi et au jeudi, `"47 */8 * * *"` à toutes les 8 h.

Alternative sans GitHub : une tâche `cron` sur un PC ou un serveur toujours allumé :
```
47 16 * * * cd /chemin/anime-music-bot && /usr/bin/python3 main.py >> bot.log 2>&1
```

## 5. Personnaliser (`config.yaml`)

- `genres` : la liste des styles musicaux tirés au hasard.
- `lyrics_language` : les langues des paroles, tirées au hasard à chaque vidéo (par défaut `["français", "anglais"]`). Mettez une seule langue pour la fixer, ou `aucune` pour une chanson instrumentale.
- `music.duration_seconds` : la durée de la chanson (10 à 300 s).
- `music.acestep.model` : `acestep-v15-xl-turbo` (meilleure qualité) ou `acestep-v15-turbo` (plus rapide, consomme moins de quota gratuit).
- `images.count` : le nombre de scènes. Plus il y en a, plus le clip est dynamique.
- `video.transition` : l'effet de transition (`fade`, `smoothleft`, `circleopen`, `dissolve`, `radial`, etc.).
- `youtube.privacy_status` : `private`, `unlisted` ou `public`.
- `youtube.publish_at_time` : une heure (ex. `"18:00"`) pour programmer la mise en ligne.
- `claude.model` : vide pour le modèle par défaut de votre abonnement, ou `opus` / `sonnet`.
- `images.provider` : `huggingface` (gratuit, par défaut), `local` (FLUX sur le processeur : gratuit et illimité, mais plusieurs minutes par image), `pollinations` (gratuit sans compte, mais basse qualité, filigrane et 1 image toutes les 45 s) ou `replicate` (payant).
- `images.fallback` : `local` par défaut, c'est-à-dire le secours sur processeur quand le quota Hugging Face est épuisé. Mettez `""` pour le désactiver.
- Options payantes, désactivées par défaut : `claude.provider: api`, `music.provider: elevenlabs` / `replicate`, `images.provider: replicate`.

## 6. Règles à respecter (sinon risque de strike ou de démonétisation)

- **Personnages et univers 100 % originaux** : le bot interdit à Claude de citer des animes, studios, personnages ou artistes existants. N'ajoutez pas de noms d'œuvres dans `config.yaml`.
- **Déclaration IA** : `contains_synthetic_media: true` coche la case « contenu altéré ou synthétique » exigée par YouTube.
- **Contenu répétitif** : YouTube peut refuser la monétisation des chaînes qui publient en masse des contenus automatisés trop similaires. Mieux vaut **1 vidéo par jour au maximum**, varier les genres et relire les premières vidéos avant de passer en `public`.
- **Droits** : ACE-Step v1.5 (MIT) et FLUX.1-schnell (Apache 2.0) autorisent l'usage commercial. Si vous passez à un service payant, vérifiez ses conditions.
- **Quota gratuit** : la musique est générée sur le processeur de GitHub, sans quota. Les images utilisent d'abord le GPU gratuit de Hugging Face, limité chaque jour. Quand ce quota est épuisé, le bot les génère sur le processeur. Il en dessine alors seulement 4 (réglage `images.local.max_images`), car chaque image prend 15 à 30 minutes. Le passage dure ainsi environ 3 heures, ce qui reste gratuit, car les minutes GitHub sont illimitées pour un dépôt public.
