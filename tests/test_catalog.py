"""Tests du catalogue des sources officielles (tâche 62), sans réseau.
Lancer : python -m unittest tests.test_catalog -v"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("GROQ_API_KEY", "gsk_cle_de_test")

import config
from rag.catalog import InvalidCatalog, LEVELS, is_official, read_catalog, summary
from scripts.download_sources import download

VALID_ENTRY = """
- id: program-2nde
  title: Programme de seconde
  type: program
  level: 2nde
  year: 2019
  url: https://eduscol.education.fr/document/23278/download
  file: program_2nde.pdf
"""


class TestCatalog(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def write(self, text: str) -> Path:
        path = Path(self.folder.name) / "catalog.yaml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_valid_entry(self):
        sources = read_catalog(self.write(VALID_ENTRY))
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].level, "2nde")
        self.assertEqual(sources[0].path, config.SOURCES_DIR / "program_2nde.pdf")

    def test_missing_field(self):
        with self.assertRaisesRegex(InvalidCatalog, "url"):
            read_catalog(self.write(VALID_ENTRY.replace(
                "  url: https://eduscol.education.fr/document/23278/download\n", "")))

    def test_unknown_field(self):
        with self.assertRaisesRegex(InvalidCatalog, "inconnu"):
            read_catalog(self.write(VALID_ENTRY + "  answer_key: yes\n"))

    def test_unknown_type(self):
        with self.assertRaisesRegex(InvalidCatalog, "type"):
            read_catalog(self.write(VALID_ENTRY.replace("type: program", "type: answer_key")))

    def test_unknown_level(self):
        with self.assertRaisesRegex(InvalidCatalog, "niveau"):
            read_catalog(self.write(VALID_ENTRY.replace("level: 2nde", "level: 6e")))

    def test_year_not_a_number(self):
        with self.assertRaisesRegex(InvalidCatalog, "année"):
            read_catalog(self.write(VALID_ENTRY.replace("year: 2019", "year: two thousand")))

    def test_private_site_rejected(self):
        text = VALID_ENTRY.replace("https://eduscol.education.fr", "https://www.answer-keys.com")
        with self.assertRaisesRegex(InvalidCatalog, "site officiel"):
            read_catalog(self.write(text))

    def test_dangerous_file_name(self):
        with self.assertRaisesRegex(InvalidCatalog, "file"):
            read_catalog(self.write(VALID_ENTRY.replace("program_2nde.pdf", "../../app.py")))

    def test_pages_field(self):
        sources = read_catalog(self.write(VALID_ENTRY + "  pages: 112-121\n"))
        self.assertEqual(sources[0].page_range(), (112, 121))
        self.assertIsNone(read_catalog(self.write(VALID_ENTRY))[0].page_range())

    def test_bad_pages_rejected(self):
        for pages in ("112", "121-112", "0-3", "a-b"):
            with self.subTest(pages=pages), self.assertRaisesRegex(InvalidCatalog, "pages"):
                read_catalog(self.write(VALID_ENTRY + f"  pages: {pages}\n"))
    def test_duplicate_rejected(self):
        with self.assertRaisesRegex(InvalidCatalog, "double"):
            read_catalog(self.write(VALID_ENTRY + VALID_ENTRY))

    def test_empty_catalog(self):
        with self.assertRaises(InvalidCatalog):
            read_catalog(self.write("[]"))

    def test_official_sites(self):
        self.assertTrue(is_official("https://eduscol.education.fr/document/1/download"))
        self.assertTrue(is_official("https://www.education.gouv.fr/bo/20/x.htm"))
        self.assertTrue(is_official("https://svt.ac-besancon.fr/sujet.pdf"))
        self.assertFalse(is_official("http://eduscol.education.fr/document/1/download"))
        self.assertFalse(is_official("https://education.fr.pirate.com/x.pdf"))
        self.assertFalse(is_official("https://www.annabac.com/sujet.pdf"))


class TestRealCatalog(unittest.TestCase):
    """Le « Fini quand » de la tâche 62, vérifié par le code."""

    def test_real_catalog_is_valid_and_complete(self):
        totals = summary(read_catalog())
        for level in LEVELS:
            with self.subTest(level=level):
                self.assertGreaterEqual(totals["programs_by_level"].get(level, 0), 1)
        self.assertGreaterEqual(totals["by_type"].get("exam", 0), 10)


class TestDownload(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.source = read_catalog()[0]

    def fake_response(self, content: bytes):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = content
        return response

    def test_pdf_saved(self):
        with patch("urllib.request.urlopen", return_value=self.fake_response(b"%PDF-1.7 ...")):
            self.assertEqual(download(self.source, Path(self.folder.name)), "ok")
        self.assertTrue((Path(self.folder.name) / self.source.file).exists())

    def test_html_page_rejected(self):
        with patch("urllib.request.urlopen", return_value=self.fake_response(b"<html>404</html>")):
            self.assertIn("pas un PDF", download(self.source, Path(self.folder.name)))
        self.assertFalse((Path(self.folder.name) / self.source.file).exists())

    def test_already_downloaded(self):
        (Path(self.folder.name) / self.source.file).write_bytes(b"%PDF already there")
        with patch("urllib.request.urlopen") as fake_network:
            self.assertEqual(download(self.source, Path(self.folder.name)), "already_there")
        fake_network.assert_not_called()


if __name__ == "__main__":
    unittest.main()