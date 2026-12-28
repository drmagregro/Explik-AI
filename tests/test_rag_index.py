"""Tests de l'ingestion et de l'index du RAG (tâche 63), sans réseau ni vrai modèle.
Lancer : python -m unittest tests.test_rag_index -v

Les PDF sont fabriqués dans un dossier temporaire et le modèle d'embeddings est remplacé
par un faux (un vecteur par mot), pour que les tests restent rapides et hors ligne.
"""
import hashlib
import math
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("GROQ_API_KEY", "gsk_cle_de_test")

import pymupdf

from rag.catalog import Source
from rag.index import build_index, search
from rag.ingestion import Word, clean_lines, ingest_all, ingest_source, split_words, to_words

FIVE_METADATA = {"level", "type", "source", "page", "theme"}

PAGE_MEIOSE = """Thème 1 - Transmission, variation et expression du patrimoine génétique
Notions
La méiose est une division cellulaire qui produit quatre cellules haploïdes.
Le brassage interchromosomique et le brassage intrachromosomique créent de la diversité.
"""
PAGE_CLIMAT = """Thème 2 - Enjeux contemporains de la planète
Notions
Le climat de la Terre varie : effet de serre, carbone, glaciers et océans.
"""


class FakeEmbedder:
    """Faux modèle : chaque mot allume une case du vecteur. Deux textes qui partagent des mots
    sont proches, comme avec un vrai modèle, mais sans rien télécharger."""
    SIZE = 256

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.SIZE
        for word in text.lower().split():
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.SIZE] += 1
        norm = math.sqrt(sum(v * v for v in vector)) or 1
        return [v / norm for v in vector]

    def embed_passages(self, texts):
        return [self._vector(t) for t in texts]

    def embed_query(self, text):
        return self._vector(text)


def make_pdf(path: Path, pages: list[str]) -> None:
    """Écrit un vrai petit PDF, une chaîne de texte par page."""
    document = pymupdf.open()
    for text in pages:
        document.new_page().insert_text((50, 72), text, fontsize=9)
    document.save(path)
    document.close()


def make_source(folder: Path, **values) -> Source:
    fields = {"id": "program-1re-spe", "title": "Programme de 1re spé", "type": "program",
              "level": "1re spé", "year": 2019, "url": "https://eduscol.education.fr/x",
              "file": "program_1re_spe.pdf"} | values
    return Source(**fields)


class TestCleaning(unittest.TestCase):

    def test_page_numbers_removed_and_words_rejoined(self):
        lines = clean_lines("Le bras-\nsage génétique\n12\nPage 3 sur 10\n  plusieurs   espaces  ")
        self.assertEqual(lines, ["Le brassage génétique", "plusieurs espaces"])

    def test_theme_and_headings_detected(self):
        words = to_words([(1, PAGE_MEIOSE), (2, PAGE_CLIMAT)])
        meiose = next(w for w in words if w.text == "méiose")
        climat = next(w for w in words if w.text == "climat")
        self.assertTrue(meiose.theme.startswith("Thème 1"))
        self.assertTrue(climat.theme.startswith("Thème 2"))
        self.assertEqual((meiose.page, climat.page), (1, 2))
        self.assertEqual(sum(w.starts_section for w in words), 4)   # 2 « Thème » + 2 « Notions »


class TestSplitting(unittest.TestCase):

    def words(self, count: int, headings: tuple[int, ...] = ()) -> list[Word]:
        return [Word(f"m{i}", 1, "", starts_section=i in headings) for i in range(count)]

    def test_cut_on_heading_between_min_and_max(self):
        pieces = split_words(self.words(1000, headings=(420,)), 300, 500, 50)
        self.assertEqual(len(pieces[0]), 420)
        self.assertEqual(pieces[1][0].text, "m420")   # le morceau suivant commence au titre

    def test_heading_too_early_is_ignored(self):
        pieces = split_words(self.words(1000, headings=(100,)), 300, 500, 50)
        self.assertEqual(len(pieces[0]), 500)

    def test_overlap_without_heading(self):
        pieces = split_words(self.words(1000), 300, 500, 50)
        self.assertEqual([w.text for w in pieces[0][-50:]], [w.text for w in pieces[1][:50]])

    def test_every_word_is_kept(self):
        pieces = split_words(self.words(1234, headings=(350, 800)), 300, 500, 50)
        kept = {w.text for piece in pieces for w in piece}
        self.assertEqual(len(kept), 1234)
        self.assertTrue(all(len(p) <= 500 for p in pieces))


class TestIngestion(unittest.TestCase):

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        patcher = patch("config.SOURCES_DIR", self.folder)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_chunk_has_its_five_metadata(self):
        source = make_source(self.folder)
        make_pdf(source.path, [PAGE_MEIOSE, PAGE_CLIMAT])
        chunks = ingest_source(source)
        self.assertTrue(chunks)
        for chunk in chunks:
            self.assertTrue(FIVE_METADATA <= chunk.metadata.keys())
            self.assertTrue(all(chunk.metadata[key] not in (None, "") for key in FIVE_METADATA))
            self.assertEqual(chunk.metadata["level"], "1re spé")
        self.assertEqual(chunks[0].id, "program-1re-spe-0000")

    def test_page_range_keeps_only_those_pages(self):
        source = make_source(self.folder, pages="2-2")
        make_pdf(source.path, [PAGE_MEIOSE, PAGE_CLIMAT])
        text = " ".join(c.text for c in ingest_source(source))
        self.assertIn("climat", text)
        self.assertNotIn("méiose", text)

    def test_missing_pdf_is_reported(self):
        present = make_source(self.folder)
        make_pdf(present.path, [PAGE_MEIOSE])
        absent = make_source(self.folder, id="program-2nde", file="absent.pdf")
        chunks, missing = ingest_all([present, absent])
        self.assertTrue(chunks)
        self.assertEqual([s.id for s in missing], ["program-2nde"])


class TestIndex(unittest.TestCase):
    """Le « Fini quand » : une requête « méiose brassage » renvoie des passages de 1re/Tle spé."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        patcher = patch("config.SOURCES_DIR", self.folder)
        patcher.start()
        self.addCleanup(patcher.stop)
        first = make_source(self.folder)
        second = make_source(self.folder, id="program-2nde", level="2nde", file="program_2nde.pdf")
        make_pdf(first.path, [PAGE_MEIOSE])
        make_pdf(second.path, [PAGE_CLIMAT])
        self.chunks, _ = ingest_all([first, second])
        self.index = self.folder / "index"
        self.embedder = FakeEmbedder()

    def test_build_counts_every_chunk(self):
        self.assertEqual(build_index(self.chunks, self.embedder, self.index), len(self.chunks))

    def test_rebuild_starts_from_scratch(self):
        build_index(self.chunks, self.embedder, self.index)
        self.assertEqual(build_index(self.chunks[:1], self.embedder, self.index), 1)

    def test_meiose_query_finds_1re_spe(self):
        build_index(self.chunks, self.embedder, self.index)
        hits = search("méiose brassage", self.embedder, n_results=1, path=self.index)
        self.assertEqual(hits[0]["metadata"]["level"], "1re spé")
        self.assertIn("méiose", hits[0]["text"])

    def test_level_filter(self):
        build_index(self.chunks, self.embedder, self.index)
        hits = search("méiose brassage", self.embedder, level="2nde", path=self.index)
        self.assertTrue(hits)
        self.assertTrue(all(h["metadata"]["level"] == "2nde" for h in hits))


if __name__ == "__main__":
    unittest.main()