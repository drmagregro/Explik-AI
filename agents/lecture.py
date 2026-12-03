"""Agent Lecture (M2) : transforme un cours en contenu structuré.

Il lit les chapitres déjà en base et, depuis la tâche 20, la photo d'une page de cours :
importer_cours l'enregistre comme chapitre, analyser_photo répond sans rien enregistrer.
Depuis la tâche 61, chercher_videos propose des vidéos YouTube sur une notion.
Jamais d'outil sensible ici : Lecture lit du contenu venu de l'extérieur (tâche 43).

Test seul : python -m agents.lecture
"""
from agents import Agent
from services.llm import ReponseAgent
from tools import Outil, choisir_outils
from tools.videos import retirer_liens_inventes


class AgentLecture(Agent):
    nom = "lecture"
    description = (
        "Agent Lecture : lit et structure un cours (photo, PDF ou chapitre déjà importé) "
        "et en extrait les notions clés, définitions et formules. À utiliser quand l'élève "
        "envoie ou mentionne un support de cours, ou demande un résumé, les notions, une fiche de révision, des flashcards ou des vidéos pour comprendre une notion."
    )
    fichier_prompt = "lecture.md"

    def outils(self) -> list[Outil]:
        return choisir_outils("lister_chapitres", "lire_chapitre", "importer_cours",
                              "analyser_photo", "generer_fiche", "generer_flashcards",
                              "chercher_videos")

    def run(self, messages: list[dict]) -> ReponseAgent:
        reponse = super().run(messages)
        # Un lien vidéo qui ne vient pas de chercher_videos est retiré (tâche 61)
        reponse.texte = retirer_liens_inventes(reponse.texte, reponse.appels)
        return reponse


if __name__ == "__main__":
    reponse = AgentLecture().run([{"role": "user", "content": "Quelles sont les notions clés du chapitre Dérivées ?"}])
    print([appel.nom for appel in reponse.appels])
    print(reponse.texte)
