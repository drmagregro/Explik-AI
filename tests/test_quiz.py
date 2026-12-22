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
        self.assertEqual(faux["fin_du_quiz"]["score"], "1/2")
        self.assertEqual(faux["fin_du_quiz"]["notions_a_revoir"], ["Dérivée d'un produit"])

    def test_reponse_non_reconnue_ne_fait_pas_avancer(self):
        self.quiz.creer(self.chapitre, 2)
        self.assertIn("erreur", self.quiz.corriger("je sais pas"))
        self.assertEqual(self.quiz.quiz.position, 0)

    def test_json_mal_forme_deux_fois(self):
        self.service.generer.return_value = ReponseLLM("pas du json", 1, 1)
        with self.assertRaises(ErreurService):
            self.quiz.creer(self.chapitre)
        self.assertEqual(self.service.generer.call_count, 2)


class TestScores(unittest.TestCase):
    """Tâche 24 : séance, réponses par notion, score et durée enregistrés en base."""

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.base = BaseDeDonnees(Path(self.dossier.name) / "test.db")
        matiere = self.base.ajouter_matiere("Maths")
        self.chapitre = self.base.ajouter_chapitre(matiere, "Dérivées", texte="(uv)' = u'v + uv'.")
        # Notion déjà connue, écrite avec d'autres majuscules que dans le QCM
        self.produit = self.base.ajouter_notion(self.chapitre, "dérivée d'un produit")
        self.service = MagicMock()
        self.service.generer.return_value = ReponseLLM(json.dumps(QUESTIONS), 10, 10)
        self.quiz = GestionnaireQuiz(self.service, self.base)
        self.temps = 0.0
        self.quiz.horloge = lambda: self.temps   # fausse horloge : on choisit la durée

    def tearDown(self):
        self.dossier.cleanup()

    def faire_quiz(self, reponses, secondes):
        self.quiz.creer(self.chapitre, len(reponses))
        for reponse in reponses:
            fin = self.quiz.corriger(reponse)
        self.temps += secondes
        return fin

    def test_seance_terminee_avec_score_et_duree(self):
        self.quiz.creer(self.chapitre, 2)
        self.quiz.corriger("B")
        self.temps = 185                      # 3 min 05 s
        fin = self.quiz.corriger("A")["fin_du_quiz"]
        seance = self.base.lister_seances("faite")[0]
        self.assertEqual((seance["activite"], seance["score"], seance["score_max"]), ("quiz", 1, 2))
        self.assertEqual(seance["duree_minutes"], 3)
        self.assertEqual(fin["duree_minutes"], 3)

    def test_erreurs_par_notion(self):
        self.quiz.creer(self.chapitre, 2)
        self.quiz.corriger("B")   # juste : dérivées usuelles
        self.quiz.corriger("A")   # faux : dérivée d'un produit
        taux = {n["nom"]: n["taux_reussite"] for n in self.base.taux_reussite_par_notion(self.chapitre)}
        # « Dérivée d'un produit » du QCM est rattachée à la notion existante, pas dupliquée
        self.assertEqual(taux, {"dérivée d'un produit": 0.0, "Dérivées usuelles": 1.0})

    def test_duree_minimale_une_minute(self):
        self.quiz.creer(self.chapitre, 1)
        self.temps = 20
        self.assertEqual(self.quiz.corriger("B")["fin_du_quiz"]["duree_minutes"], 1)

    def test_reponses_gardees_si_quiz_remplace(self):
        self.quiz.creer(self.chapitre, 2)
        self.quiz.corriger("A")                         # une réponse, puis nouveau quiz
        self.quiz.creer(self.chapitre, 2)
        self.assertEqual(len(self.base.lister_seances("manquee")), 1)
        self.assertEqual(self.base.taux_reussite_par_notion(self.chapitre)[0]["nb_reponses"], 1)

    def test_progression_par_rapport_au_quiz_precedent(self):
        premier = self.faire_quiz(["A", "A"], 60)["fin_du_quiz"]     # 0/2
        self.assertNotIn("progression", premier)                     # rien à comparer
        second = self.faire_quiz(["B", "B"], 60)["fin_du_quiz"]      # 2/2
        self.assertEqual(second["progression"],
                         "100 % de bonnes réponses, contre 0 % au quiz précédent "
                         "sur ce chapitre (+100 points)")

    def test_notions_connues_envoyees_au_modele(self):
        self.quiz.creer(self.chapitre, 2)
        demande = self.service.generer.call_args[0][0][0]["content"]
        self.assertIn("Notions déjà connues du chapitre : dérivée d'un produit", demande)


class TestExamen(unittest.TestCase):
    """Tâche 53 : examen blanc chronométré, multi-chapitres, noté et enregistré."""

    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.base = BaseDeDonnees(Path(self.dossier.name) / "test.db")
        matiere = self.base.ajouter_matiere("Maths")
        self.derivees = self.base.ajouter_chapitre(matiere, "Dérivées", texte="(uv)' = u'v + uv'.")
        self.limites = self.base.ajouter_chapitre(matiere, "Limites", texte="Une limite est…")
        self.service = MagicMock()
        self.service.generer.return_value = ReponseLLM(json.dumps(QUESTIONS), 10, 10)
        self.examen = GestionnaireQuiz(self.service, self.base)
        self.temps = 0.0
        self.examen.horloge = lambda: self.temps

    def tearDown(self):
        self.dossier.cleanup()

    def test_melange_les_chapitres_sans_donner_les_reponses(self):
        sujet = self.examen.creer_examen([self.derivees, self.limites], 4)
        self.assertEqual([q["chapitre"] for q in sujet["questions"]],
                         ["Dérivées", "Dérivées", "Limites", "Limites"])
        self.assertEqual(sujet["duree_minutes"], 6)   # 4 questions × 1 min 30
        self.assertNotIn("bonne_reponse", json.dumps(sujet))
        self.assertEqual(self.service.generer.call_count, 2)   # un appel par chapitre

    def test_chrono_et_note_enregistree(self):
        self.examen.creer_examen([self.derivees, self.limites], 4, duree_minutes=10)
        self.temps = 240
        self.assertEqual(self.examen.temps_restant(), 360)
        bilan = self.examen.rendre_examen(["B", "A", "B", ""])   # 2 justes, 1 fausse, 1 sans réponse
        self.assertEqual((bilan["score"], bilan["note_sur_20"]), ("2/4", 10.0))
        self.assertEqual((bilan["duree_minutes"], bilan["temps_depasse"], bilan["sans_reponse"]), (4, False, 1))
        self.assertEqual(bilan["score_par_notion"], {"Dérivées usuelles": "2/2", "Dérivée d'un produit": "0/2"})
        self.assertEqual(bilan["notions_a_revoir"], ["Dérivée d'un produit"])
        self.assertEqual(len(bilan["correction"]), 4)
        seance = self.base.lister_seances("faite")[0]
        self.assertEqual((seance["activite"], seance["score"], seance["score_max"], seance["duree_minutes"]),
                         ("examen", 2, 4, 4))
        self.assertEqual(len(self.base._lire("SELECT * FROM reponses WHERE seance_id = ?", (seance["id"],))), 4)

    def test_temps_depasse_signale_mais_corrige(self):
        self.examen.creer_examen([self.derivees], 2, duree_minutes=1)
        self.temps = 100
        self.assertLess(self.examen.temps_restant(), 0)
        bilan = self.examen.rendre_examen(["B", "B"])
        self.assertTrue(bilan["temps_depasse"])
        self.assertEqual(bilan["score"], "2/2")

    def test_rendre_deux_fois_ou_sans_examen(self):
        self.assertIn("erreur", self.examen.rendre_examen(["A"]))
        self.examen.creer_examen([self.derivees], 2)
        self.examen.rendre_examen(["B", "B"])
        self.assertIn("erreur", self.examen.rendre_examen(["B", "B"]))

    def test_nombre_de_reponses_incorrect_n_enregistre_rien(self):
        self.examen.creer_examen([self.derivees], 2)
        self.assertIn("erreur", self.examen.rendre_examen(["B"]))
        self.assertEqual(self.base.lister_seances("faite"), [])

    def test_examen_remplace_marque_manque(self):
        self.examen.creer_examen([self.derivees], 2)
        self.examen.creer_examen([self.derivees], 2)
        self.assertEqual(len(self.base.lister_seances("manquee")), 1)

    def test_chapitre_inconnu_ou_vide(self):
        with self.assertRaises(ErreurService):
            self.examen.creer_examen([999])
        with self.assertRaises(ErreurService):
            self.examen.creer_examen([])

    def test_n_entre_pas_dans_la_progression_des_quiz(self):
        self.examen.creer_examen([self.derivees], 2)
        self.examen.rendre_examen(["B", "B"])
        self.assertEqual(self.base.historique_quiz(self.derivees), [])

    def test_outils_de_l_agent_tiennent_dans_la_limite(self):
        from agents.quiz import AgentQuiz
        from tools import BoiteAOutils, TAILLE_MAX_RESULTAT
        grosses = [{"question": f"Question {i} assez longue pour ressembler à un vrai sujet de SVT ?",
                    "choix": [f"Un choix détaillé numéro {j} de la question {i}, avec des mots" for j in range(4)],
                    "bonne_reponse": "A", "explication": "Une explication de deux phrases. " * 3,
                    "notion": f"Notion {i}"} for i in range(10)]
        self.service.generer.return_value = ReponseLLM(json.dumps(grosses), 10, 10)
        boite = BoiteAOutils(AgentQuiz(self.service).outils())
        sujet = boite.executer("creer_examen", json.dumps({"chapitre_ids": [self.derivees]}))
        self.assertLess(len(sujet), TAILLE_MAX_RESULTAT)
        self.assertIn("10. ", json.loads(sujet)["sujet"])
        bilan = boite.executer("rendre_examen", json.dumps({"reponses": ["B"] * 10}))   # tout faux
        self.assertLess(len(bilan), TAILLE_MAX_RESULTAT)
        self.assertEqual(json.loads(bilan)["score"], "0/10")


if __name__ == "__main__":
    unittest.main()