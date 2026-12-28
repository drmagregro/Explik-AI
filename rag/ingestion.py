"""Ingestion du corpus officiel (tâche 63) : PDF -> morceaux avec métadonnées.

Pour chaque document du catalogue :
1. on extrait le texte page par page (PyMuPDF), en gardant le numéro de page ;
2. on le découpe en morceaux de 300 à 500 mots, en coupant de préférence sur un titre
   (« Thème 1 », « Notions », « Capacités », « Exercice 2 »…), avec 50 mots de
   chevauchement quand on doit couper au milieu d'un paragraphe ;
3. on colle à chaque morceau ses métadonnées : niveau, type, source, page et thème.

Aucun appel réseau ni modèle ici : tout est du code, donc testable.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

import config
from rag.catalog import Source

# Une ligne qui commence par l'un de ces mots ouvre une nouvelle partie du document
HEADING = re.compile(
    r"^(thème|theme|partie|chapitre|notions?|capacités|objectifs|exercice|document)\b",
    re.IGNORECASE,
)
# Le thème d'un programme : « Thème 1 - La Terre, la vie et l'organisation du vivant »
THEME = re.compile(r"^th[èe]me\s+\d+[a-z]?\b.*", re.IGNORECASE)
# Pour un sujet d'examen, l'exercice joue le rôle du thème
EXERCISE = re.compile(r"^exercice\s+\d+\b.*", re.IGNORECASE)
# Lignes sans contenu : numéros de page seuls, « Page 3 sur 10 », « 3/10 »
NOISE = re.compile(r"^(page\s*)?\d+(\s*(sur|/)\s*\d+)?$", re.IGNORECASE)
THEME_MAX_CHARS = 120


@dataclass
class Word:
    """Un mot du document, avec l'endroit où il se trouve."""
    text: str
    page: int
    theme: str
    starts_section: bool = False   # vrai pour le premier mot d'un titre


@dataclass
class Chunk:
    """Un morceau prêt à être indexé."""
    id: str
    text: str
    metadata: dict = field(default_factory=dict)


def extract_pages(path: Path, page_range: tuple[int, int] | None = None) -> list[tuple[int, str]]:
    """Texte de chaque page : [(numéro de page à partir de 1, texte), ...]."""
    pages = []
    with pymupdf.open(path) as document:
        first, last = page_range or (1, document.page_count)
        for number in range(first, min(last, document.page_count) + 1):
            pages.append((number, document[number - 1].get_text("text")))
    return pages


def clean_lines(text: str) -> list[str]:
    """Lignes utiles d'une page : sans les numéros de page, sans les mots coupés en fin de ligne."""
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)   # « bras-\nsage » -> « brassage »
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return [line for line in lines if line and not NOISE.match(line)]


def to_words(pages: list[tuple[int, str]]) -> list[Word]:
    """Tous les mots du document, chacun avec sa page, son thème et les débuts de titres."""
    words, theme = [], ""
    for page, text in pages:
        for line in clean_lines(text):
            is_heading = bool(HEADING.match(line))
            if THEME.match(line) or EXERCISE.match(line):
                theme = line[:THEME_MAX_CHARS]
            for position, token in enumerate(line.split()):
                words.append(Word(token, page, theme, starts_section=is_heading and position == 0))
    return words


def split_words(words: list[Word], min_words: int = config.CHUNK_MIN_WORDS,
                max_words: int = config.CHUNK_MAX_WORDS,
                overlap: int = config.CHUNK_OVERLAP_WORDS) -> list[list[Word]]:
    """Découpe en morceaux de min_words à max_words mots.

    On coupe sur le dernier titre trouvé entre min_words et max_words. S'il n'y en a pas,
    on coupe à max_words et le morceau suivant reprend les « overlap » derniers mots,
    pour ne pas perdre le sens d'une phrase coupée en deux.
    """
    pieces, start = [], 0
    while start < len(words):
        end = min(start + max_words, len(words))
        next_start = end
        if end < len(words):
            cut = next((i for i in range(end, start + min_words, -1) if words[i].starts_section), None)
            if cut is not None:
                end = next_start = cut
            else:
                next_start = end - overlap
        pieces.append(words[start:end])
        start = next_start
    return pieces


def ingest_source(source: Source) -> list[Chunk]:
    """Transforme un PDF du catalogue en morceaux. Lève FileNotFoundError s'il manque."""
    if not source.path.exists():
        raise FileNotFoundError(source.path)
    words = to_words(extract_pages(source.path, source.page_range()))
    chunks = []
    for number, piece in enumerate(split_words(words)):
        chunks.append(Chunk(
            id=f"{source.id}-{number:04d}",
            text=" ".join(w.text for w in piece),
            metadata={
                # Les 5 métadonnées demandées par la tâche 63
                "level": source.level,
                "type": source.type,
                "source": source.id,
                "page": piece[0].page,
                "theme": piece[0].theme,
                # Pour citer la source dans la réponse du coach
                "title": source.title,
                "url": source.url,
                "year": source.year,
            },
        ))
    return chunks


def ingest_all(sources: list[Source]) -> tuple[list[Chunk], list[Source]]:
    """Morceaux de tous les documents présents, et la liste des documents manquants."""
    chunks, missing = [], []
    for source in sources:
        try:
            chunks.extend(ingest_source(source))
        except FileNotFoundError:
            missing.append(source)
    return chunks, missing