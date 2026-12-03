"""Quiz personnalisés (tâche 23) : un QCM tiré du cours, au niveau de l'élève,
qui vise en priorité ses notions fragiles.

Le modèle écrit les questions, mais c'est le code qui corrige : on compare la lettre
choisie à la bonne réponse. Une correction fiable, et la même à chaque fois.

Tâche 24 : chaque quiz est enregistré en base comme une séance. Chaque réponse y est
gardée avec sa notion, puis la séance reçoit le score et la durée. C'est ce qui nourrit
notions_a_revoir, les notions fragiles du quiz suivant et les pages de suivi.
"""
import json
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


class GestionnaireQuiz:
    """Crée un quiz personnalisé et corrige les réponses, une question à la fois."""

    def __init__(self, service: ServiceLLM | None = None, base: BaseDeDonnees | None = None):
        self.service = service or ServiceLLM()
        self.base = base or BaseDeDonnees()
        self.quiz: Quiz | None = None   # un seul quiz en cours (l'appli n'a qu'un élève)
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

    def creer(self, chapitre_id: int, nombre_questions: int = 5) -> dict:
        """Génère un nouveau quiz et renvoie la première question."""
        chapitre = self.base.obtenir_chapitre(chapitre_id)
        if chapitre is None:
            raise ErreurService(f"Le chapitre {chapitre_id} n'existe pas.")
        if not chapitre["texte"].strip():
            raise ErreurService(f"Le chapitre « {chapitre['titre']} » n'a pas de texte de cours.")
        nombre = max(1, min(int(nombre_questions), 10))

        demande = [{"role": "user", "content": self._demande(chapitre, nombre)}]
        for essai in (1, 2):   # JSON mal formé : on relance une fois, puis on signale
            try:
                questions = lire_questions(self.service.generer(demande).texte)
                break
            except ValueError as erreur:   # json.JSONDecodeError en est un
                if essai == 2:
                    raise ErreurService("Le modèle n'a pas renvoyé de quiz lisible. "
                                        "Réessaie dans un instant.") from erreur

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