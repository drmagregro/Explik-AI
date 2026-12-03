"""Orchestrateur (M1) : comprend la demande de l'élève et la confie au bon agent.

Pour lui, chaque agent spécialisé est un outil « demander_agent_<nom> » : appeler cet outil
lance la boucle de l'agent, avec son propre prompt et ses propres outils. Chaque niveau
garde sa limite de tours (config.MAX_TOURS_AGENT).

Son prompt contient aussi un résumé du profil de l'élève (tâche 17), relu en base à
chaque message.

Test seul : python -m agents.orchestrateur
"""
from datetime import date

from agents import Agent, lister_etapes
from agents.lecture import AgentLecture
from agents.quiz import AgentQuiz
from agents.suivi import AgentSuivi
from services.llm import ReponseAgent, ServiceLLM
from storage.database import BaseDeDonnees
from tools import BoiteAOutils, Outil, ValidationRequise
from tools.videos import retirer_liens_inventes


class Orchestrateur(Agent):
    nom = "orchestrateur"
    description = "Comprend la demande de l'élève et la délègue au bon agent spécialisé."
    fichier_prompt = "orchestrateur.md"

    def __init__(self, service: ServiceLLM | None = None, base: BaseDeDonnees | None = None):
        super().__init__(service)
        self.base = base or BaseDeDonnees()
        # Un seul client Groq partagé par l'orchestrateur et ses agents
        self.agents = [AgentLecture(self.service), AgentQuiz(self.service), AgentSuivi(self.service)]

    def outils(self) -> list[Outil]:
        return [agent.comme_outil() for agent in self.agents]

    def prompt(self) -> str:
        # Personnalité du coach (system.md) + règles de délégation + profil de l'élève.
        # Relu à chaque message : un profil modifié est pris en compte tout de suite.
        parties = [self.service.charger_prompt_systeme(), super().prompt(), self.contexte_profil()]
        return "\n\n".join(partie for partie in parties if partie)

    def contexte_profil(self) -> str:
        """Résumé du profil (prompts/profil.md) : le coach connaît l'élève sans appeler d'outil.

        Vide s'il n'y a pas encore de profil (avant le questionnaire d'accueil).
        """
        profil = self.base.obtenir_profil()
        if profil is None:
            return ""
        echeance, jours_restants = "non précisée", "?"
        if profil["echeance"]:
            jour = date.fromisoformat(profil["echeance"])
            echeance = jour.strftime("%d/%m/%Y")
            # Calculé ici : le modèle se trompe souvent quand il compte les jours lui-même
            jours_restants = (jour - date.today()).days
        matieres = ", ".join(m["nom"] for m in self.base.lister_matieres()) or "non précisées"
        return self.service.charger_prompt_systeme("profil.md").format(
            prenom=profil["prenom"], objectif=profil["objectif"], matieres=matieres,
            niveau_actuel=profil["niveau_actuel"], niveau_vise=profil["niveau_vise"],
            echeance=echeance, jours_restants=jours_restants,
            minutes_par_jour=profil["minutes_par_jour"],
            difficultes=profil["difficultes"] or "aucune",
        )

    def run(self, messages: list[dict]) -> ReponseAgent:
        """Comme Agent.run, avec trois différences :

        - chaque agent reçoit aussi les derniers échanges de la conversation ;
        - si un agent a répondu, c'est sa réponse qu'on renvoie telle quelle. En la
          réécrivant, l'orchestrateur perdait parfois tout son contenu (un planning
          réduit à « Voici ton planning ») ;
        - si un agent demande une action sensible, on renvoie une réponse en attente ;
        - la réponse liste les étapes (agent, outil, arguments) pour l'interface.

        Les outils sont recréés à chaque appel plutôt que de stocker la conversation
        dans l'objet : l'orchestrateur est partagé par toutes les sessions Streamlit.
        """
        journal: list[ReponseAgent] = []
        outils = [agent.comme_outil(messages, journal) for agent in self.agents]
        try:
            reponse = self.service.generer_avec_outils(
                messages, BoiteAOutils(outils), prompt_systeme=self.prompt(),
            )
        except ValidationRequise as pause:
            # Un agent attend la décision de l'élève : la demande s'arrête ici.
            # À la reprise (reprendre), c'est la réponse de l'agent qui sera montrée.
            return ReponseAgent("", [], 0, 0, en_attente=pause.action)
        if journal:
            reponse.texte = journal[-1].texte
        else:
            # Réponse directe : l'orchestrateur n'a aucun outil vidéo, tout lien YouTube est inventé
            reponse.texte = retirer_liens_inventes(reponse.texte, [])
        reponse.etapes = [etape for sous_reponse in journal
                          for etape in lister_etapes(sous_reponse.agent, sous_reponse.appels)]
        return reponse


if __name__ == "__main__":
    # Les 4 demandes de la validation clé de la tâche 15, plus l'échéance (tâche 17)
    orchestrateur = Orchestrateur()
    print("--- Contexte profil injecté ---")
    print(orchestrateur.contexte_profil() or "(aucun profil en base)")
    for demande in ["Fais-moi un quiz sur la cellule", "Voici une photo de mon cours",
                    "Quel est mon planning ?", "Bonjour", "C'est quand mon échéance ?"]:
        reponse = orchestrateur.run([{"role": "user", "content": demande}])
        agents = [appel.nom for appel in reponse.appels] or ["aucun agent"]
        print(f"\n« {demande} » -> {', '.join(agents)}")
        for etape in reponse.etapes:
            print(f"   [{etape.agent}] {etape.outil}({etape.arguments})")
        print("   " + reponse.texte[:150].replace("\n", " "))