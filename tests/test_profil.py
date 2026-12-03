"""Tests du questionnaire d'accueil (tâche 17). Lancer : python -m unittest tests.test_profil -v"""
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("GROQ_API_KEY", "gsk_cle_de_test")

from agents.orchestrateur import Orchestrateur
from storage.database import BaseDeDonnees


class TestProfil(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.base = BaseDeDonnees(Path(self.dossier.name) / "test.db")

    def tearDown(self):
        self.dossier.cleanup()

    def test_pas_de_profil_au_depart(self):
        # C'est ce qui déclenche l'affichage du questionnaire
        self.assertIsNone(self.base.obtenir_profil())

    def test_matieres_sans_doublon(self):
        self.base.ajouter_matieres(["Maths", "Biologie"])
        self.base.ajouter_matieres(["maths ", "Physique", ""])
        noms = sorted(m["nom"] for m in self.base.lister_matieres())
        self.assertEqual(noms, ["Biologie", "Maths", "Physique"])

    def test_profil_dans_le_contexte_de_l_orchestrateur(self):
        echeance = date.today() + timedelta(days=30)
        self.base.ajouter_matieres(["Maths"])
        self.base.enregistrer_profil("Léa", "Partiel : maths", "Moyen", "Bon",
                                     echeance.isoformat(), 45, "")
        prompt = Orchestrateur(base=self.base).prompt()
        self.assertIn(echeance.strftime("%d/%m/%Y"), prompt)
        self.assertIn("dans 30 jours", prompt)
        self.assertIn("Maths", prompt)

    def test_avertissement_rgpd_a_accepter(self):
        # Pas de profil : pas d'accord. Profil créé : toujours pas d'accord tant qu'on n'a pas coché
        self.assertFalse(self.base.rgpd_accepte())
        self.base.enregistrer_profil("Léa", "Bac : SVT", "Moyen", "Bon", "2027-06-15", 45)
        self.assertFalse(self.base.rgpd_accepte())
        self.base.accepter_rgpd()
        self.assertTrue(self.base.rgpd_accepte())
        # Modifier le profil ne remet pas l'accord à zéro
        self.base.enregistrer_profil("Léa", "Bac : SVT", "Bon", "Très bon", "2027-06-15", 60)
        self.assertTrue(self.base.rgpd_accepte())

    def test_aucun_print_hors_des_tests_manuels(self):
        # Tâche 44 : rien du contenu des messages, de l'audio ou des images ne part dans les logs.
        # Les seuls print autorisés sont dans les blocs « if __name__ == "__main__" » (tests à la main).
        racine = Path(__file__).resolve().parent.parent
        for fichier in racine.glob("[!.]*/*.py"):
            if fichier.parts[-2] in ("tests", "venv", ".venv"):
                continue
            code = fichier.read_text(encoding="utf-8").split('if __name__ == "__main__"')[0]
            with self.subTest(fichier=fichier.name):
                self.assertNotIn("print(", code)
                self.assertNotIn("logging", code)
        self.assertNotIn("print(", (racine / "app.py").read_text(encoding="utf-8"))

    def test_sans_profil_le_prompt_reste_valide(self):
        self.assertNotIn("Profil de l'élève", Orchestrateur(base=self.base).prompt())


if __name__ == "__main__":
    unittest.main()