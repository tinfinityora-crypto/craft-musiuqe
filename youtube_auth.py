"""À lancer UNE SEULE FOIS sur votre ordinateur pour autoriser le bot à publier sur votre chaîne.

    python youtube_auth.py client_secret.json

Un navigateur s'ouvre : connectez-vous avec le compte Google de la chaîne et acceptez.
Le script affiche ensuite YT_CLIENT_ID, YT_CLIENT_SECRET et YT_REFRESH_TOKEN à copier
dans votre fichier .env ou dans les secrets GitHub.
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

from pipeline.youtube import SCOPES


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    flow = InstalledAppFlow.from_client_secrets_file(sys.argv[1], scopes=SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    with open(sys.argv[1], encoding="utf-8") as f:
        info = next(iter(json.load(f).values()))
    print("\nAjoutez ces valeurs à .env ou aux secrets GitHub :\n")
    print(f"YT_CLIENT_ID={info['client_id']}")
    print(f"YT_CLIENT_SECRET={info['client_secret']}")
    print(f"YT_REFRESH_TOKEN={creds.refresh_token}")


if __name__ == "__main__":
    main()
