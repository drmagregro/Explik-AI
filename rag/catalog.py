"""Catalogue des sources officielles de SVT (tâche 62).

Le catalogue (sources/catalog.yaml) décrit chaque document du corpus : son type, son
niveau, son année et son lien officiel. C'est lui, et pas le PDF, qui est dans Git :
les PDF sont téléchargés dans data/sources/ avec scripts/download_sources.py.

Le code vérifie le catalogue avant tout usage : un champ manquant, un niveau inconnu ou
un lien qui ne vient pas d'un site officiel est refusé. Le RAG ne doit citer que des
textes de l'Éducation nationale.
"""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import yaml

import config

TYPES = ("program", "resource", "exam")
LEVELS = ("cycle 4", "2nde", "1re spé", "Tle spé")
# Sites officiels acceptés : le ministère, Éduscol et les sites académiques (ac-xxx.fr)
OFFICIAL_DOMAINS = ("education.gouv.fr", "education.fr")
REQUIRED_FIELDS = ("id", "title", "type", "level", "year", "url", "file")
OPTIONAL_FIELDS = ("code", "pages")


class InvalidCatalog(ValueError):
    """Le catalogue contient une erreur : le message dit laquelle et où."""


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    type: str
    level: str
    year: int
    url: str
    file: str
    code: str = ""   # code officiel imprimé sur un sujet d'examen, ex. 24-SVTJ1ME1
    pages: str = ""  # pages du PDF à garder, ex. "112-121" (vide = tout le document)

    @property
    def path(self) -> Path:
        """Où le PDF est rangé une fois téléchargé."""
        return config.SOURCES_DIR / self.file

    def page_range(self) -> tuple[int, int] | None:
        """Première et dernière page à garder (numéros du lecteur PDF, à partir de 1), ou None."""
        if not self.pages:
            return None
        first, last = self.pages.split("-")
        return int(first), int(last)


def is_official(url: str) -> bool:
    """Vrai si le lien est en https sur un site de l'Éducation nationale."""
    link = urlparse(str(url))
    host = link.hostname or ""
    official = any(host == d or host.endswith("." + d) for d in OFFICIAL_DOMAINS)
    # Site académique : le nom de domaine se termine par « ac-quelquechose.fr »
    parts = host.split(".")
    academic = len(parts) >= 2 and parts[-1] == "fr" and parts[-2].startswith("ac-")
    return link.scheme == "https" and (official or academic)


def _check_entry(n: int, entry) -> Source:
    """Transforme une entrée du YAML en Source, ou lève InvalidCatalog."""
    if not isinstance(entry, dict):
        raise InvalidCatalog(f"Entrée n° {n} : un dictionnaire est attendu.")
    name = entry.get("id", f"n° {n}")
    missing = [f for f in REQUIRED_FIELDS if not str(entry.get(f) or "").strip()]
    if missing:
        raise InvalidCatalog(f"Entrée {name} : champ(s) manquant(s) : {', '.join(missing)}.")
    unknown = set(entry) - set(REQUIRED_FIELDS) - set(OPTIONAL_FIELDS)
    if unknown:
        raise InvalidCatalog(f"Entrée {name} : champ(s) inconnu(s) : {', '.join(sorted(unknown))}.")
    if entry["type"] not in TYPES:
        raise InvalidCatalog(f"Entrée {name} : type « {entry['type']} » inconnu ({', '.join(TYPES)}).")
    if entry["level"] not in LEVELS:
        raise InvalidCatalog(f"Entrée {name} : niveau « {entry['level']} » inconnu ({', '.join(LEVELS)}).")
    if not isinstance(entry["year"], int) or not 2015 <= entry["year"] <= 2100:
        raise InvalidCatalog(f"Entrée {name} : l'année doit être un nombre, par exemple 2024.")
    if not is_official(entry["url"]):
        raise InvalidCatalog(f"Entrée {name} : le lien doit être en https sur un site officiel "
                             f"(Éduscol, education.gouv.fr, site académique) : {entry['url']}")
    file = str(entry["file"])
    if not file.endswith(".pdf") or "/" in file or "\\" in file or file.startswith("."):
        raise InvalidCatalog(f"Entrée {name} : « file » doit être un simple nom en .pdf.")
    pages = str(entry.get("pages") or "")
    if pages and not _valid_pages(pages):
        raise InvalidCatalog(f"Entrée {name} : « pages » doit ressembler à 112-121.")
    return Source(**{f: entry[f] for f in REQUIRED_FIELDS},
                  code=str(entry.get("code") or ""), pages=pages)


def _valid_pages(pages: str) -> bool:
    """Vrai pour « 112-121 » : deux nombres, le premier au moins 1 et pas plus grand que le second."""
    parts = pages.split("-")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return False
    return 1 <= int(parts[0]) <= int(parts[1])


def read_catalog(path: Path | None = None) -> list[Source]:
    """Lit et vérifie le catalogue. Lève InvalidCatalog à la première erreur."""
    path = Path(path or config.SOURCES_CATALOG)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise InvalidCatalog("Le catalogue doit être une liste d'entrées non vide.")
    sources = [_check_entry(n, entry) for n, entry in enumerate(data, start=1)]
    for field in ("id", "file", "url"):
        duplicates = [v for v, count in Counter(getattr(s, field) for s in sources).items() if count > 1]
        if duplicates:
            raise InvalidCatalog(f"Champ « {field} » en double : {', '.join(duplicates)}.")
    return sources


def summary(sources: list[Source]) -> dict:
    """Combien de documents par type et par niveau : pour vérifier que le corpus est complet."""
    return {
        "by_type": dict(Counter(s.type for s in sources)),
        "programs_by_level": dict(Counter(s.level for s in sources if s.type == "program")),
    }