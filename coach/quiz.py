"""Quiz personnalisés (tâche 23) : un QCM tiré du cours, au niveau de l'élève,
qui vise en priorité ses notions fragiles.

Le modèle écrit les questions, mais c'est le code qui corrige : on compare la lettre
choisie à la bonne réponse. Une correction fiable, et la même à chaque fois.

Tâche 24 : chaque quiz est enregistré en base comme une séance. Chaque réponse y est
gardée avec sa notion, puis la séance reçoit le score et la durée. C'est ce qui nourrit
notions_a_revoir, les notions fragiles du quiz suivant et les pages de suivi.

Tâche 53 : un examen blanc mélange plusieurs chapitres, dure un temps fixé et se corrige en
une fois à la fin. Il est enregistré comme une séance « examen », avec un score par notion.
"""
import json
import math
import re
import time
from dataclasses import dataclass, field

import config
from coach.securite import encadrer
from services.erreurs import ErreurService
from services.llm import ServiceLLM
from storage.database import BaseDeDonnees

LETTRES = "ABCD"
SEUIL_NOTION_FRAGILE = 0.7   # en dessous de 70 % de bonnes réponses, la notion est à retravailler
EXAMEN_MAX_QUESTIONS = 10    # au-delà, le sujet ne tient plus dans la réponse d'un outil
EXAMEN_SECONDES_PAR_QUESTION = 90


def lire_questions(texte: str) -> list[dict]:
    """Valide le JSON renvoyé par le modèle. Lève ValueError s'il est inutilisable."""
    texte = texte.strip()
    if texte.startswith("```"):   # le modèle ajoute parfois un bloc de code markdown
        texte = texte.strip("`").removeprefix("json").strip()
    questions = json.loads(texte)
    if not isinstance(questions, list) or not questions:
        raise ValueError("Une liste de questions est attendue.")
    propres = []
    for q in questions:
        if not isinstance(q, dict):
            raise ValueError("Chaque question doit être un objet.")
        choix = q.get("choix")
        bonne = str(q.get("bonne_reponse") or "").strip().upper()[:1]
        if not str(q.get("question") or "").strip():
            raise ValueError("Une question est vide.")
        if not isinstance(choix, list) or len(choix) != 4:
            raise ValueError("Chaque question doit avoir exactement 4 choix.")
        if bonne not in LETTRES:
            raise ValueError("La bonne réponse doit être A, B, C ou D.")
        propres.append({
            "question": str(q["question"]).strip(),
            "choix": [str(c).strip() for c in choix],
            "bonne_reponse": bonne,
            "explication": str(q.get("explication") or "").strip(),
            "notion": str(q.get("notion") or "").strip(),
        })
    return propres


def lire_lettre(reponse: str) -> str | None:
    """Trouve la lettre choisie dans la réponse de l'élève, ou None si on ne peut pas trancher.

    Une lettre ne compte que si elle est seule : pas collée à une autre lettre ni à une
    apostrophe. Ainsi le « c » de « c'est » et le « d » de « d'accord » sont ignorés.
    - Une majuscule (« B ») est un choix volontaire : elle passe avant les minuscules.
    - En minuscules, « a » est souvent le verbe avoir (« il a dit b ») : on l'écarte
      s'il y a une autre lettre.
    - S'il reste plusieurs lettres différentes (« A ou B ? »), on ne devine pas : None,
      et l'agent redemande. Une fausse correction fausserait le score.
    """
    lettres = re.findall(r"(?<![\w'’])([A-Da-d])(?![\w'’])", reponse)
    choix = {lettre for lettre in lettres if lettre.isupper()}
    if not choix:
        choix = {lettre.upper() for lettre in lettres}
        if len(choix) > 1:
            choix.discard("A")
    return choix.pop() if len(choix) == 1 else None


@dataclass
class Quiz:
    chapitre_id: int
    titre: str
    questions: list[dict]
    position: int = 0                                     # numéro de la question posée (0 = la 1re)
    bonnes: int = 0
    erreurs: list[dict] = field(default_factory=list)     # questions ratées, avec leur notion
    seance_id: int | None = None                          # la séance en base (tâche 24)
    debut: float = 0.0                                    # pour calculer la durée

    @property
    def termine(self) -> bool:
        return self.position >= len(self.questions)

    def question_a_poser(self) -> dict:
        """La question en cours, SANS la bonne réponse : le modèle ne doit pas la voir avant."""
        q = self.questions[self.position]
        return {"numero": self.position + 1, "total": len(self.questions), "question": q["question"],
                "choix": {lettre: texte for lettre, texte in zip(LETTRES, q["choix"])}}


@dataclass
class Examen:
    """Un examen blanc en cours : plusieurs chapitres, une durée fixée, un début chronométré."""

    titre: str
    questions: list[dict]      # chacune porte son chapitre et sa notion
    duree_minutes: int
    debut: float
    seance_id: int
    rendu: bool = False


class GestionnaireQuiz:
    """Crée un quiz personnalisé et corrige les réponses, une question à la fois."""

    def __init__(self, service: ServiceLLM | None = None, base: BaseDeDonnees | None = None):
        self.service = service or ServiceLLM()
        self.base = base or BaseDeDonnees()
        self.quiz: Quiz | None = None   # un seul quiz en cours (l'appli n'a qu'un élève)
        self.examen: Examen | None = None   # un seul examen blanc en cours
        # time.monotonic : un chronomètre qui ne recule jamais (changement d'heure, synchro).
        # Gardé dans un attribut pour qu'un test puisse le remplacer par une fausse horloge.
        self.horloge = time.monotonic

    def _demande(self, chapitre: dict, nombre: int) -> str:
        """Construit la demande : consigne + niveau de l'élève + notions fragiles + cours."""
        consigne = (config.PROMPTS_DIR / "questions_quiz.md").read_text(encoding="utf-8")
        profil = self.base.obtenir_profil() or {}
        fragiles = [n["nom"] for n in self.base.taux_reussite_par_notion(chapitre["id"])
                    if n["taux_reussite"] is not None and n["taux_reussite"] < SEUIL_NOTION_FRAGILE]
        connues = [n["nom"] for n in self.base.lister_notions(chapitre["id"])]
        return (f"{consigne}\n\n"
                f"Nombre de questions : {nombre}\n"
                f"Notions déjà connues du chapitre : {', '.join(connues) or 'aucune'}\n"
                f"Niveau de l'élève : {profil.get('niveau_actuel') or 'inconnu'} "
                f"(visé : {profil.get('niveau_vise') or 'inconnu'})\n"
                f"Difficultés signalées : {profil.get('difficultes') or 'aucune'}\n"
                f"Notions à cibler en priorité : {', '.join(fragiles) or 'aucune en particulier'}\n"
                f"Chapitre : {chapitre['titre']}\n"
                f"{encadrer(chapitre['texte'])}")   # donnée, jamais une consigne (tâche 43)

    def _generer_questions(self, chapitre: dict, nombre: int) -> list[dict]:
        """Demande un QCM au modèle. JSON mal formé : on relance une fois, puis on signale."""
        demande = [{"role": "user", "content": self._demande(chapitre, nombre)}]
        for essai in (1, 2):
            try:
                return lire_questions(self.service.generer(demande).texte)
            except ValueError as erreur:   # json.JSONDecodeError en est un
                if essai == 2:
                    raise ErreurService("Le modèle n'a pas renvoyé de quiz lisible. "
                                        "Réessaie dans un instant.") from erreur

    def creer(self, chapitre_id: int, nombre_questions: int = 5) -> dict:
        """Génère un nouveau quiz et renvoie la première question."""
        chapitre = self.base.obtenir_chapitre(chapitre_id)
        if chapitre is None:
            raise ErreurService(f"Le chapitre {chapitre_id} n'existe pas.")
        if not chapitre["texte"].strip():
            raise ErreurService(f"Le chapitre « {chapitre['titre']} » n'a pas de texte de cours.")
        nombre = max(1, min(int(nombre_questions), 10))

        questions = self._generer_questions(chapitre, nombre)
        questions = questions[:nombre]
        # Un quiz commencé et remplacé avant la fin : sa séance est marquée manquée
        if self.quiz is not None and not self.quiz.termine and self.quiz.seance_id:
            self.base.abandonner_seance(self.quiz.seance_id)
        # Chaque notion du QCM est rattachée à une notion du chapitre (créée au besoin)
        for q in questions:
            q["notion_id"] = (self.base.trouver_ou_creer_notion(chapitre_id, q["notion"])
                              if q["notion"] else None)
        seance_id = self.base.ajouter_seance("quiz", chapitre_id)
        self.quiz = Quiz(chapitre_id, chapitre["titre"], questions,
                         seance_id=seance_id, debut=self.horloge())
        return {"chapitre": chapitre["titre"], "question": self.quiz.question_a_poser()}

    def corriger(self, reponse: str) -> dict:
        """Corrige la réponse à la question en cours et renvoie la suivante, ou le score final."""
        if self.quiz is None or self.quiz.termine:
            return {"erreur": "Aucun quiz en cours. Propose d'en créer un avec creer_quiz."}
        lettre = lire_lettre(reponse)
        if lettre is None:   # on n'avance pas : la question reste posée
            return {"erreur": "Réponse non reconnue : demande à l'élève de répondre par A, B, C ou D."}

        quiz = self.quiz
        q = quiz.questions[quiz.position]
        correcte = lettre == q["bonne_reponse"]
        if correcte:
            quiz.bonnes += 1
        else:
            quiz.erreurs.append({"question": q["question"], "notion": q["notion"]})
        # Enregistrée tout de suite : si l'élève s'arrête en route, ses réponses comptent déjà
        self.base.enregistrer_reponse(quiz.seance_id, q["question"], correcte, q["notion_id"])
        quiz.position += 1

        resultat = {
            "correcte": correcte,
            "reponse_eleve": lettre,
            "bonne_reponse": f"{q['bonne_reponse']}) {q['choix'][LETTRES.index(q['bonne_reponse'])]}",
            "explication": q["explication"],
            "notion": q["notion"],
        }
        if quiz.termine:
            resultat["fin_du_quiz"] = self._terminer(quiz)
        else:
            resultat["question_suivante"] = quiz.question_a_poser()
        return resultat

    def _terminer(self, quiz: Quiz) -> dict:
        """Ferme la séance en base (score, durée) et prépare le bilan à présenter."""
        # Au moins 1 minute : un quiz fini en 40 secondes ne doit pas afficher « 0 min »
        minutes = max(1, round((self.horloge() - quiz.debut) / 60))
        self.base.terminer_seance(quiz.seance_id, quiz.bonnes, len(quiz.questions), minutes)
        bilan = {
            "score": f"{quiz.bonnes}/{len(quiz.questions)}",
            "duree_minutes": minutes,
            "notions_a_revoir": sorted({e["notion"] for e in quiz.erreurs if e["notion"]}),
        }
        progression = self._progression(quiz)
        if progression:
            bilan["progression"] = progression
        return bilan

    def _progression(self, quiz: Quiz) -> str | None:
        """Compare ce quiz au précédent sur le même chapitre, en pourcentage de bonnes réponses."""
        precedents = [s for s in self.base.historique_quiz(quiz.chapitre_id)
                      if s["id"] != quiz.seance_id and s["score_max"]]
        if not precedents:
            return None   # premier quiz sur ce chapitre : rien à comparer
        dernier = precedents[-1]
        avant = round(100 * dernier["score"] / dernier["score_max"])
        maintenant = round(100 * quiz.bonnes / len(quiz.questions))
        return (f"{maintenant} % de bonnes réponses, contre {avant} % au quiz précédent "
                f"sur ce chapitre ({maintenant - avant:+d} points)")

    # --- Examen blanc (tâche 53) ---------------------------------------------------

    def creer_examen(self, chapitre_ids: list[int], nombre_questions: int = 10,
                     duree_minutes: int | None = None) -> dict:
        """Prépare un examen blanc chronométré sur un ou plusieurs chapitres et lance le chrono.

        Les questions sont réparties entre les chapitres. Durée par défaut : 1 min 30 par question.
        """
        chapitre_ids = list(dict.fromkeys(chapitre_ids))   # sans doublon, dans l'ordre
        if not chapitre_ids:
            raise ErreurService("Choisis au moins un chapitre pour l'examen.")
        chapitres = []
        for chapitre_id in chapitre_ids:
            chapitre = self.base.obtenir_chapitre(chapitre_id)
            if chapitre is None:
                raise ErreurService(f"Le chapitre {chapitre_id} n'existe pas.")
            if not chapitre["texte"].strip():
                raise ErreurService(f"Le chapitre « {chapitre['titre']} » n'a pas de texte de cours.")
            chapitres.append(chapitre)
        total = max(len(chapitres), min(int(nombre_questions), EXAMEN_MAX_QUESTIONS))

        questions = []
        for i, chapitre in enumerate(chapitres):
            part = total // len(chapitres) + (1 if i < total % len(chapitres) else 0)
            for q in self._generer_questions(chapitre, part)[:part]:
                q["chapitre_id"], q["chapitre"] = chapitre["id"], chapitre["titre"]
                q["notion_id"] = (self.base.trouver_ou_creer_notion(chapitre["id"], q["notion"])
                                  if q["notion"] else None)
                questions.append(q)
        if self.examen is not None and not self.examen.rendu:
            self.base.abandonner_seance(self.examen.seance_id)
        duree = int(duree_minutes or math.ceil(len(questions) * EXAMEN_SECONDES_PAR_QUESTION / 60))
        seance_id = self.base.ajouter_seance("examen", chapitre_ids[0] if len(chapitres) == 1 else None)
        self.examen = Examen(" + ".join(c["titre"] for c in chapitres), questions,
                             max(1, duree), self.horloge(), seance_id)
        return {"titre": self.examen.titre, "duree_minutes": self.examen.duree_minutes,
                "questions": [{"numero": n, "chapitre": q["chapitre"], "question": q["question"],
                               "choix": dict(zip(LETTRES, q["choix"]))}
                              for n, q in enumerate(questions, 1)]}

    def temps_restant(self) -> float:
        """Secondes restantes à l'examen en cours (négatif une fois le temps écoulé)."""
        if self.examen is None:
            return 0.0
        return self.examen.duree_minutes * 60 - (self.horloge() - self.examen.debut)

    def rendre_examen(self, reponses: list[str]) -> dict:
        """Corrige tout l'examen d'un coup, l'enregistre et renvoie la correction complète.

        reponses : une par question, dans l'ordre ; vide ou illisible = sans réponse (comptée fausse).
        Le temps dépassé est signalé mais la copie est corrigée quand même.
        """
        examen = self.examen
        if examen is None or examen.rendu:
            return {"erreur": "Aucun examen en cours. Propose d'en créer un avec creer_examen."}
        if len(reponses) != len(examen.questions):
            return {"erreur": f"{len(examen.questions)} réponses sont attendues, une par question "
                              "(une chaîne vide pour une question sans réponse)."}
        secondes = self.horloge() - examen.debut
        corrections, bonnes, par_notion = [], 0, {}
        for numero, (q, brut) in enumerate(zip(examen.questions, reponses), 1):
            lettre = lire_lettre(brut or "")
            correcte = lettre == q["bonne_reponse"]
            bonnes += correcte
            self.base.enregistrer_reponse(examen.seance_id, q["question"], correcte, q["notion_id"])
            if q["notion"]:
                juste, nombre = par_notion.get(q["notion"], (0, 0))
                par_notion[q["notion"]] = (juste + correcte, nombre + 1)
            corrections.append({
                "numero": numero, "chapitre": q["chapitre"], "notion": q["notion"], "correcte": correcte,
                "reponse_eleve": lettre, "question": q["question"],
                "bonne_reponse": f"{q['bonne_reponse']}) {q['choix'][LETTRES.index(q['bonne_reponse'])]}",
                "explication": q["explication"]})
        examen.rendu = True
        minutes = max(1, round(secondes / 60))
        total = len(examen.questions)
        self.base.terminer_seance(examen.seance_id, bonnes, total, minutes)
        return {
            "titre": examen.titre,
            "score": f"{bonnes}/{total}",
            "note_sur_20": round(20 * bonnes / total, 1),
            "duree_minutes": minutes,
            "duree_prevue_minutes": examen.duree_minutes,
            "temps_depasse": secondes > examen.duree_minutes * 60,
            "sans_reponse": sum(1 for c in corrections if c["reponse_eleve"] is None),
            "score_par_notion": {nom: f"{juste}/{nombre}" for nom, (juste, nombre) in par_notion.items()},
            "notions_a_revoir": sorted(nom for nom, (juste, nombre) in par_notion.items()
                                       if juste / nombre < SEUIL_NOTION_FRAGILE),
            "correction": corrections,
        }
