"""Outil d'export Anki (sensible : l'élève confirme avant, avec le deck et le nombre de cartes)."""
import config
from coach.anki import exporter_chapitre
from tools import Outil


def creer_outil_export_anki(base) -> Outil:
    def exporter_anki(chapitre_id: int):
        return exporter_chapitre(base, chapitre_id, config.DATA_DIR / "exports")

    def resumer(chapitre_id: int) -> str:
        chapitre = base.obtenir_chapitre(chapitre_id)
        if chapitre is None:
            return f"Exporter vers Anki le chapitre n°{chapitre_id} (introuvable)"
        nombre = len(base.lister_contenus(chapitre_id, "flashcard"))
        return f"Exporter vers Anki {nombre} flashcards du chapitre « {chapitre['titre']} » (fichier .apkg)"

    return Outil(
        "exporter_anki",
        "Exporte les flashcards d'un chapitre en paquet Anki (.apkg). Uniquement si l'élève le "
        "demande. L'appel affiche lui-même une confirmation : ne la demande pas par écrit avant. "
        "Le fichier est ensuite téléchargeable dans la page Documents.",
        {"type": "object",
         "properties": {"chapitre_id": {"type": "integer",
                                        "description": "Identifiant du chapitre, donné par lister_chapitres."}},
         "required": ["chapitre_id"]},
        exporter_anki, sensible=True, resumer=resumer,
    )
