"""Tests des quiz personnalisés. Lancer : python -m unittest tests.test_quiz -v"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

os.environ.setdefault("GROQ_API_KEY", "gsk_cle_de_test")

from coach.quiz import GestionnaireQuiz, lire_lettre, lire_questions
from services.erreurs import ErreurService
from services.llm import ReponseLLM
from storage.database import BaseDeDonnees

QUESTIONS = [
    {"question": "Dérivée de x² ?", "choix": ["x", "2x", "x²", "2"], "bonne_reponse": "B",
     "explication": "(x^n)' = n·x^(n-1).", "notion": "Dérivées usuelles"},
    {"question": "(uv)' = ?", "choix": ["u'v'", "u'v + uv'", "u'v - uv'", "uv'"], "bonne_reponse": "b",
     "explication": "Règle du produit.", "notion": "Dérivée d'un produit"},
]


class TestQuiz(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.base = BaseDeDonnees(Path(self.dossier.name) / "test.db")
        matiere = self.base.ajouter_matiere("Maths")
        self.chapitre = self.base.ajouter_chapitre(matiere, "Dérivées", texte="(uv)' = u'v + uv'.")
        self.base.enregistrer_profil("Léa", "Partiels", "moyen", "bon", "2027-01-15", 60)
        self.service = MagicMock()
        self.service.generer.return_value = ReponseLLM(json.dumps(QUESTIONS), 10, 10)
        self.quiz = GestionnaireQuiz(self.service, self.base)

    def tearDown(self):
        self.dossier.cleanup()

    def test_lire_lettre(self):
        for texte, attendu in [("b", "B"), ("B)", "B"), ("je dirais C", "C"), ("aucune idée", None)]:
            self.assertEqual(lire_lettre(texte), attendu, texte)

    def test_lettre_dans_une_phrase(self):
        self.assertEqual(lire_lettre("c'est la b"), "B")
        self.assertEqual(lire_lettre("d'accord, B"), "B")
        self.assertEqual(lire_lettre("l'élève a répondu D"), "D")
        self.assertEqual(lire_lettre("il a dit b"), "B")
        self.assertEqual(lire_lettre("C’est C"), "C")      # apostrophe typographique
        self.assertEqual(lire_lettre("c'est a"), "A")

    def test_reponse_ambigue(self):
        self.assertIsNone(lire_lettre("A ou B ?"))
        self.assertIsNone(lire_lettre("b ou c, je sais pas"))

    def test_json_invalide_refuse(self):
        mauvais = [{"question": "?", "choix": ["a", "b"], "bonne_reponse": "A"}]
        with self.assertRaises(ValueError):
            lire_questions(json.dumps(mauvais))

    def test_premiere_question_sans_la_reponse(self):
        debut = self.quiz.creer(self.chapitre, 2)
        self.assertEqual(debut["question"]["numero"], 1)
        self.assertNotIn("bonne_reponse", json.dumps(debut))
        demande = self.service.generer.call_args[0][0][0]["content"]
        self.assertIn("Niveau de l'élève : moyen", demande)   # personnalisation

    def test_quiz_complet(self):
        self.quiz.creer(self.chapitre, 2)
        juste = self.quiz.corriger("B")
        self.assertTrue(juste["correcte"])
        self.assertEqual(juste["question_suivante"]["numero"], 2)
        faux = self.quiz.corriger("je dirais A")
        self.assertFalse(faux["correcte"])
        self.assertEqual(faux["fin_du_quiz"], {"score": "1/2", "notions_a_revoir": ["Dérivée d'un produit"]})

    def test_reponse_non_reconnue_ne_fait_pas_avancer(self):
        self.quiz.creer(self.chapitre, 2)
        self.assertIn("erreur", self.quiz.corriger("je sais pas"))
        self.assertEqual(self.quiz.quiz.position, 0)

    def test_json_mal_forme_deux_fois(self):
        self.service.generer.return_value = ReponseLLM("pas du json", 1, 1)
        with self.assertRaises(ErreurService):
            self.quiz.creer(self.chapitre)
        self.assertEqual(self.service.generer.call_count, 2)


if __name__ == "__main__":
    unittest.main()