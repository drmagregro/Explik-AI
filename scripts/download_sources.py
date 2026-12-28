"""Télécharge les PDF officiels du catalogue dans data/sources/ (tâche 62).

Lancer depuis la racine du projet : python -m scripts.download_sources

- Les fichiers déjà présents ne sont pas retéléchargés (on peut relancer sans risque).
- Un fichier qui ne commence pas par « %PDF » est refusé : souvent une page d'erreur HTML.
- data/ est ignoré par Git : les PDF restent sur ton disque, seul le catalogue est partagé.
"""
import ssl
import urllib.error
import urllib.request
from pathlib import Path

import certifi

import config
from rag.catalog import Source, read_catalog

TIMEOUT_SECONDS = 60
MAX_SIZE = 50 * 1024 * 1024   # 50 Mo : au-delà, ce n'est pas un sujet ou un programme normal
# education.gouv.fr refuse (403) les programmes qui ne se présentent pas comme un navigateur
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
    "Accept": "application/pdf,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9",
}


def download(source: Source, folder: Path) -> str:
    """Télécharge un document. Renvoie « already_there », « ok » ou un message d'erreur."""
    target = folder / source.file
    if target.exists() and target.stat().st_size > 0:
        return "already_there"
    context = ssl.create_default_context(cafile=certifi.where())
    request = urllib.request.Request(source.url, headers=HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=context) as response:
            content = response.read(MAX_SIZE + 1)
    except urllib.error.HTTPError as error:
        if error.code == 403:
            return ("refusé par le site (403) : télécharge-le dans ton navigateur et enregistre-le "
                    f"dans data/sources/ sous le nom {source.file}")
        return f"erreur réseau ({error})"
    except (urllib.error.URLError, TimeoutError) as error:
        return f"erreur réseau ({error})"
    if len(content) > MAX_SIZE:
        return "fichier trop gros (plus de 50 Mo)"
    if not content.startswith(b"%PDF"):
        return "ce n'est pas un PDF (lien à vérifier dans le catalogue)"
    # On écrit d'abord dans un fichier temporaire : pas de PDF à moitié écrit si ça coupe
    temporary = target.with_suffix(".part")
    temporary.write_bytes(content)
    temporary.replace(target)
    return "ok"


def download_all(folder: Path | None = None) -> dict[str, str]:
    """Télécharge tout le catalogue. Renvoie {id du document: résultat}."""
    folder = Path(folder or config.SOURCES_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    return {source.id: download(source, folder) for source in read_catalog()}


if __name__ == "__main__":
    results = download_all()
    for source_id, result in results.items():
        symbol = "✓" if result in ("ok", "already_there") else "✗"
        print(f"{symbol} {source_id} : {result}")
    errors = [r for r in results.values() if r not in ("ok", "already_there")]
    print(f"\n{len(results) - len(errors)}/{len(results)} documents dans {config.SOURCES_DIR}")
    if errors:
        raise SystemExit(1)