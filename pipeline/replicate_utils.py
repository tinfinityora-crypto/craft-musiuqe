"""Aide pour enregistrer les sorties de replicate.run() (FileOutput, liste ou URL)."""
from __future__ import annotations

from pathlib import Path

import requests


def save_replicate_output(output, out_path: Path) -> Path:
    if isinstance(output, (list, tuple)):
        if not output:
            raise RuntimeError("Replicate n'a renvoyé aucun fichier.")
        output = output[0]

    if hasattr(output, "read"):  # replicate.helpers.FileOutput
        out_path.write_bytes(output.read())
    elif isinstance(output, str) and output.startswith("http"):
        resp = requests.get(output, timeout=300)
        resp.raise_for_status()
        out_path.write_bytes(resp.content)
    else:
        raise RuntimeError(f"Sortie Replicate inattendue : {output!r}")
    return out_path
