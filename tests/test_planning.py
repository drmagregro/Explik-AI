"""Tests de la génération du programme, sans réseau. Lancer : python -m unittest tests.test_planning -v"""
import json
import os
import tempfile
import unittest
from collections import defaultdict
from datetime import date
from pathlib import Path

os.environ.setdefault("GROQ_API_KEY", "gsk_cle_de_test")

from agents.suivi import AgentSuivi
from coach.planning import generer_programme
from services.erreurs import ErreurService
from storage.database import BaseDeDonnees
from tools import BoiteAOutils, choisir_outils

AUJOURDHUI = date(2027, 1, 4)


class TestPlanning(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.base = BaseDeDonnees(Path(self.dossier.name) / "test.db")
        matiere = self.base.ajouter_matiere("SVT")
        self.immunite = self.base.ajouter_chapitre(matiere, "Immunité", difficulte=5, ordre=1)
        self.genetique = self.base.ajouter_chapitre(matiere, "Génétique", difficulte=2, ordre=2)
        self.climat = self.base.ajouter_chapitre(matiere, "Climat", difficulte=2, ordre=3)
        self.base.enregistrer_profil("Léa", "Bac SVT", "moyen", "bon", "2027-01-20", 60)

    def tearDown(self):
        self.dossier.cleanup()

    def programme(self):
        return generer_programme(self.base, AUJOURDHUI)

    def test_couvre_tous_les_chapitres_avant_l_echeance(self):
        resultat = self.programme()
        self.assertTrue(resultat["complet"])
        self.assertEqual(resultat["non_couverts"], [])
        seances = self.base.lister_programme()
        self.assertEqual({s["chapitre_id"] for s in seances},
                         {self.immunite, self.genetique, self.climat})
        self.assertTrue(all(AUJOURDHUI.isoformat() <= s["date_prevue"] < "2027-01-20" for s in seances))

    def test_ne_depasse_jamais_le_temps_par_jour(self):
        for minutes in (20, 30, 60, 90):
            self.base.enregistrer_profil("Léa", "Bac SVT", "moyen", "bon", "2027-02-20", minutes)
            self.programme()
            par_jour = defaultdict(int)
            for s in self.base.lister_programme():
                par_jour[s["date_prevue"]] += s["duree_minutes"]
            self.assertLessEqual(max(par_jour.values()), minutes, minutes)

    def test_parcours_fiche_flashcards_quiz_puis_examens_en_dernier(self):
        self.programme()
        activites = [s["activite"] for s in self.base.lister_programme() if s["chapitre_id"] == self.immunite]
        self.assertEqual(activites, ["fiche", "flashcards", "quiz", "examen"])
        toutes = [s["activite"] for s in self.base.lister_programme()]
        premier_examen = toutes.index("examen")
        self.assertNotIn("fiche", toutes[premier_examen:])   # le dernier tour ne contient que des examens

    def test_chapitre_difficile_en_premier(self):
        premiere = self.base.lister_programme()[0] if self.programme() else None
        self.assertEqual(premiere["chapitre_id"], self.immunite)

    def test_notions_fragiles_font_monter_un_chapitre(self):
        notion = self.base.ajouter_notion(self.climat, "Effet de serre")
        seance = self.base.ajouter_seance("quiz", self.climat)
        for juste in (False, False, False, True):
            self.base.enregistrer_reponse(seance, "?", juste, notion)
        resultat = self.programme()
        ordre = [c["chapitre"] for c in resultat["chapitres"]]
        self.assertLess(ordre.index("Climat"), ordre.index("Génétique"))
        climat = next(c for c in resultat["chapitres"] if c["chapitre"] == "Climat")
        self.assertEqual(climat["notions_fragiles"], ["Effet de serre"])

    def test_resultat_reproductible(self):
        self.assertEqual(self.programme(), self.programme())

    def test_pas_assez_de_temps_programme_allege_puis_signale(self):
        self.base.enregistrer_profil("Léa", "Bac SVT", "moyen", "bon", "2027-01-06", 30)
        resultat = self.programme()   # 2 jours de 30 min
        self.assertFalse(resultat["complet"])
        self.assertTrue(resultat["non_couverts"])
        par_jour = defaultdict(int)
        for s in self.base.lister_programme():
            par_jour[s["date_prevue"]] += s["duree_minutes"]
        self.assertLessEqual(max(par_jour.values()), 30)

    def test_formule_allegee_quand_le_temps_manque_un_peu(self):
        self.base.enregistrer_profil("Léa", "Bac SVT", "moyen", "bon", "2027-01-08", 60)   # 4 jours
        resultat = self.programme()
        self.assertTrue(resultat["complet"])
        self.assertNotIn("examen", resultat["formule"])

    def test_nouveau_programme_remplace_l_ancien_sans_toucher_aux_seances_faites(self):
        faite = self.base.ajouter_seance("quiz", self.immunite)
        self.base.terminer_seance(faite, 3, 5, 10)
        en_cours = self.base.ajouter_seance("quiz", self.climat)   # quiz commencé, sans date prévue
        self.programme()
        nombre = len(self.base.lister_programme())
        self.programme()
        self.assertEqual(len(self.base.lister_programme()), nombre)
        statuts = {s["id"]: s["statut"] for s in self.base.lister_seances()}
        self.assertEqual(statuts[faite], "faite")
        self.assertEqual(statuts[en_cours], "prevue")

    def test_profil_incomplet_ou_echeance_passee(self):
        with self.assertRaises(ErreurService):
            generer_programme(BaseDeDonnees(Path(self.dossier.name) / "vide.db"), AUJOURDHUI)
        self.base.enregistrer_profil("Léa", "Bac SVT", "moyen", "bon", "2027-01-04", 60)
        with self.assertRaises(ErreurService):
            self.programme()

    def test_outil_renvoie_un_json_valide_et_court(self):
        matiere = self.base.lister_matieres()[0]["id"]
        for i in range(12):
            self.base.ajouter_chapitre(matiere, f"Chapitre {i}", difficulte=3)
        self.base.enregistrer_profil("Léa", "Bac SVT", "moyen", "bon", "2027-03-30", 45)
        boite = BoiteAOutils(choisir_outils("generer_programme", base=self.base))
        sortie = json.loads(boite.executer("generer_programme", "{}"))   # tronqué = JSON invalide
        self.assertTrue(sortie["complet"])

    def test_agent_suivi_a_l_outil(self):
        noms = {o.nom for o in AgentSuivi.outils(AgentSuivi.__new__(AgentSuivi))}
        self.assertIn("generer_programme", noms)


if __name__ == "__main__":
    unittest.main()
