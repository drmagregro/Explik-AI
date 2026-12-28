"""Outil de génération du programme de révision, exposé à l'agent Suivi."""
from coach.planning import NB_PROCHAINES, generer_programme
from tools import Outil


def creer_outil_programme(base) -> Outil:
    def generer():
        programme = generer_programme(base)
        # Le détail complet est en base ; au modèle on renvoie de quoi l'expliquer, en restant court
        for chapitre in programme["chapitres"]:
            chapitre["seances"] = chapitre["seances"][:NB_PROCHAINES]
        return programme

    return Outil(
        "generer_programme",
        "Calcule le programme de révision jusqu'à l'échéance du profil : pour chaque chapitre "
        "fiche, flashcards, QCM puis examen blanc, en commençant par les chapitres difficiles ou "
        "aux notions fragiles, sans dépasser le temps disponible par jour. Enregistre les séances "
        "prévues et remplace l'ancien programme. Renvoie un résumé à expliquer à l'élève.",
        {"type": "object", "properties": {}}, generer,
    )
