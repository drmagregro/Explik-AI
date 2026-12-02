"""Tests de l'export Anki. Lancer : python -m unittest tests.test_anki -v"""
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

os.environ.setdefault("GROQ_API_KEY", "gsk_cle_de_test")

from coach.anki import construire_paquet, exporter_chapitre
from storage.database import BaseDeDonnees
from tools import creer_outils_coach


class TestAnki(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.base = BaseDeDonnees(Path(self.dossier.name) / "test.db")
        matiere = self.base.ajouter_matiere("Maths")
        self.chapitre = self.base.ajouter_chapitre(matiere, "Dérivées", texte="cours")
        self.vide = self.base.ajouter_chapitre(matiere, "Vide", texte="cours")
        self.base.ajouter_contenu(self.chapitre, "flashcard", "c", "Qu'est-ce qu'une dérivée ?", "Une pente")

    def tearDown(self):
        self.dossier.cleanup()

    def test_paquet_est_un_zip_anki(self):
        octets = construire_paquet("Maths::Dérivées", self.base.lister_contenus(self.chapitre, "flashcard"))
        chemin = Path(self.dossier.name) / "x.apkg"
        chemin.write_bytes(octets)
        with zipfile.ZipFile(chemin) as z:
            self.assertIn("collection.anki2", z.namelist())

    def test_export_ecrit_le_fichier(self):
        res = exporter_chapitre(self.base, self.chapitre, Path(self.dossier.name) / "out")
        self.assertEqual((res["deck"], res["nombre_cartes"]), ("Maths::Dérivées", 1))
        self.assertTrue(Path(res["fichier"]).exists())

    def test_chapitre_sans_cartes_ou_inconnu(self):
        with self.assertRaises(ValueError):
            exporter_chapitre(self.base, self.vide, Path(self.dossier.name))
        with self.assertRaises(ValueError):
            exporter_chapitre(self.base, 999, Path(self.dossier.name))

    def test_outil_sensible_avec_resume(self):
        boite = creer_outils_coach(self.base)
        self.assertTrue(boite.est_sensible("exporter_anki"))
        self.assertIn("1 flashcards", boite.resumer("exporter_anki", f'{{"chapitre_id": {self.chapitre}}}'))
        self.assertIn("confirmation", boite.executer("exporter_anki", f'{{"chapitre_id": {self.chapitre}}}'))
