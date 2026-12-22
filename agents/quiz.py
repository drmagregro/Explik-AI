"""Agent Quiz (M3) : interroge l'élève, corrige et explique.

Tâche 23 : il crée un QCM personnalisé (coach/quiz.py) et le fait passer question par
question. La correction est faite par le code, l'agent se contente de la présenter.

Tâche 53 : il lance aussi des examens blancs chronométrés sur plusieurs chapitres.

Test seul : python -m agents.quiz
"""
from agents import Agent
from coach.quiz import GestionnaireQuiz
from services.llm import ServiceLLM
from tools import Outil, choisir_outils


class AgentQuiz(Agent):
    nom = "quiz"
    description = (
        "Agent Quiz : interroge l'élève sur un chapitre avec un QCM adapté à son niveau, "
        "corrige ses réponses et explique une notion mal comprise avec des exemples. "
        "Il lance aussi des examens blancs chronométrés sur plusieurs chapitres. "
        "À utiliser quand l'élève veut être interrogé, s'entraîner, passer un examen blanc, "
        "répond à une question de quiz ou veut se faire expliquer une notion."
    )
    fichier_prompt = "quiz.md"

    def __init__(self, service: ServiceLLM | None = None):
        super().__init__(service)
        # Créé une seule fois : il garde le quiz en cours d'un message à l'autre
        self.gestionnaire = GestionnaireQuiz(self.service)

    def outils(self) -> list[Outil]:
        return choisir_outils("obtenir_profil", "lister_chapitres", "lire_chapitre",
                              "notions_a_revoir") + self._outils_quiz()

    def _outils_quiz(self) -> list[Outil]:
        creer = Outil(
            "creer_quiz",
            "Crée un nouveau QCM sur un chapitre, adapté au niveau de l'élève et centré sur ses "
            "notions fragiles. Renvoie la première question à poser. Remplace le quiz en cours.",
            {"type": "object",
             "properties": {
                 "chapitre_id": {"type": "integer",
                                 "description": "Identifiant du chapitre, donné par lister_chapitres."},
                 "nombre_questions": {"type": "integer",
                                      "description": "Nombre de questions (5 par défaut, 10 au maximum)."},
             },
             "required": ["chapitre_id"]},
            self.gestionnaire.creer,
        )
        corriger = Outil(
            "corriger_reponse",
            "Corrige la réponse de l'élève à la question de quiz en cours. Renvoie si c'est juste, "
            "la bonne réponse, l'explication, puis la question suivante ou le score final.",
            {"type": "object",
             "properties": {"reponse": {"type": "string",
                                        "description": "La réponse de l'élève, telle qu'il l'a écrite."}},
             "required": ["reponse"]},
            self.gestionnaire.corriger,
        )
        return [creer, corriger, *self._outils_examen()]

    def _outils_examen(self) -> list[Outil]:
        def creer_examen(chapitre_ids: list[int], nombre_questions: int = 10,
                         duree_minutes: int | None = None):
            examen = self.gestionnaire.creer_examen(chapitre_ids, nombre_questions, duree_minutes)
            # Le sujet en texte : bien plus court que du JSON, pour tenir dans la réponse d'un outil
            sujet = "\n\n".join(
                f"{q['numero']}. [{q['chapitre']}] {q['question']}\n"
                + "\n".join(f"{lettre}) {texte}" for lettre, texte in q["choix"].items())
                for q in examen["questions"])
            return {"titre": examen["titre"], "duree_minutes": examen["duree_minutes"],
                    "nombre_questions": len(examen["questions"]), "sujet": sujet}

        def rendre_examen(reponses: list[str]):
            bilan = self.gestionnaire.rendre_examen(reponses)
            if "erreur" in bilan:
                return bilan
            # Le sujet est déjà dans la conversation : on ne renvoie pas les énoncés. Justes : juste
            # le numéro ; fautes : réponse, bonne réponse et explication
            bilan["correction"] = [
                {"numero": c["numero"], "correcte": True} if c["correcte"] else
                {k: c[k] for k in ("numero", "notion", "reponse_eleve", "bonne_reponse", "explication")}
                for c in bilan["correction"]]
            return bilan

        creer = Outil(
            "creer_examen",
            "Crée un examen blanc chronométré qui mélange un ou plusieurs chapitres et lance le chrono. "
            "Renvoie le sujet complet à présenter à l'élève (toutes les questions d'un coup) et sa durée. "
            "Remplace l'examen en cours.",
            {"type": "object",
             "properties": {
                 "chapitre_ids": {"type": "array", "items": {"type": "integer"},
                                  "description": "Identifiants des chapitres, donnés par lister_chapitres."},
                 "nombre_questions": {"type": "integer",
                                      "description": "Nombre de questions (10 par défaut et au maximum)."},
                 "duree_minutes": {"type": "integer",
                                   "description": "Durée en minutes (par défaut 1 min 30 par question)."},
             },
             "required": ["chapitre_ids"]},
            creer_examen,
        )
        rendre = Outil(
            "rendre_examen",
            "Corrige l'examen blanc en cours à partir des réponses de l'élève, l'enregistre et renvoie "
            "la note, le temps, le score par notion et la correction.",
            {"type": "object",
             "properties": {"reponses": {"type": "array", "items": {"type": "string"},
                                         "description": "Une réponse (A, B, C ou D) par question, dans "
                                                        "l'ordre ; chaîne vide si l'élève n'a pas répondu."}},
             "required": ["reponses"]},
            rendre_examen,
        )
        return [creer, rendre]


if __name__ == "__main__":
    # Un petit quiz dans le terminal : l'agent pose, on répond, il corrige
    agent = AgentQuiz()
    conversation = [{"role": "user", "content": "Fais-moi un quiz de 3 questions sur les dérivées."}]
    for _ in range(4):
        reponse = agent.run(conversation)
        print(f"\n[outils] {[appel.nom for appel in reponse.appels]}\n{reponse.texte}")
        if agent.gestionnaire.quiz is None or agent.gestionnaire.quiz.termine:
            break
        conversation += [{"role": "assistant", "content": reponse.texte},
                         {"role": "user", "content": input("\nTa réponse > ")}]