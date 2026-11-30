"""Agent Quiz (M3) : interroge l'élève, corrige et explique.

Tâche 23 : il crée un QCM personnalisé (coach/quiz.py) et le fait passer question par
question. La correction est faite par le code, l'agent se contente de la présenter.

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
        "À utiliser quand l'élève veut être interrogé, s'entraîner, répond à une question de quiz "
        "ou veut se faire expliquer une notion."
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
        return [creer, corriger]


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