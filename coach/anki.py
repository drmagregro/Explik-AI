"""Export des flashcards d'un chapitre vers Anki (paquet .apkg, importable par un double-clic)."""
import tempfile
import zlib
from pathlib import Path

import genanki

from storage.database import BaseDeDonnees

# Identifiants du modèle de carte : fixes, sinon Anki créerait un doublon à chaque import.
ID_MODELE = 1607392319
CSS = """
.card { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 22px;
        text-align: center; color: #1f2340; background: #f4f2ff; padding: 20px; }
.carte { background: #ffffff; border-radius: 16px; padding: 28px 22px; max-width: 560px;
         margin: 0 auto; border-top: 6px solid #8b5cf6; box-shadow: 0 4px 16px rgba(80, 60, 160, .15); }
.etiquette { font-size: 12px; letter-spacing: 2px; text-transform: uppercase; font-weight: 700;
             color: #8b5cf6; margin-bottom: 14px; }
.reponse .etiquette { color: #16a34a; }
.reponse { border-top-color: #22c55e; }
.texte { line-height: 1.45; }
hr#answer { border: none; height: 0; margin: 0; }
.nightMode.card, .night_mode.card { background: #12121a; color: #eceaff; }
.nightMode .carte, .night_mode .carte { background: #1e1e2e; box-shadow: none; }
"""

MODELE = genanki.Model(
    ID_MODELE, "Explik AI - Question/Réponse",
    fields=[{"name": "Question"}, {"name": "Reponse"}],
    templates=[{
        "name": "Carte 1",
        "qfmt": '<div class="carte"><div class="etiquette">Question</div>'
                '<div class="texte">{{Question}}</div></div>',
        "afmt": '<div class="carte"><div class="etiquette">Question</div>'
                '<div class="texte">{{Question}}</div></div>'
                '<hr id=answer>'
                '<div class="carte reponse" style="margin-top:16px"><div class="etiquette">Réponse</div>'
                '<div class="texte">{{Reponse}}</div></div>',
    }],
    css=CSS,
)


def _id_stable(texte: str) -> int:
    """Même texte -> même id (hash() de Python change à chaque lancement)."""
    return zlib.crc32(texte.encode("utf-8")) + 2**30


def construire_paquet(titre_deck: str, cartes: list[dict]) -> bytes:
    """Fabrique le .apkg d'un deck. Un ré-export du même deck met à jour les cartes dans Anki."""
    deck = genanki.Deck(_id_stable(titre_deck), titre_deck)
    for carte in cartes:
        # guid = la question : Anki reconnaît la carte au ré-import au lieu de la dupliquer
        deck.add_note(genanki.Note(model=MODELE, fields=[carte["contenu"], carte["reponse"] or ""],
                                   guid=genanki.guid_for(titre_deck, carte["contenu"])))
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "deck.apkg"
        genanki.Package(deck).write_to_file(chemin)
        return chemin.read_bytes()


def exporter_chapitre(base: BaseDeDonnees, chapitre_id: int, dossier: Path) -> dict:
    """Écrit le .apkg des flashcards d'un chapitre dans `dossier`. Renvoie deck, nombre et chemin."""
    chapitre = base.obtenir_chapitre(chapitre_id)
    if chapitre is None:
        raise ValueError(f"Aucun chapitre avec l'id {chapitre_id}.")
    cartes = base.lister_contenus(chapitre_id, "flashcard")
    if not cartes:
        raise ValueError(f"Le chapitre « {chapitre['titre']} » n'a pas de flashcards.")
    matiere = next((m["nom"] for m in base.lister_matieres() if m["id"] == chapitre["matiere_id"]), "")
    deck = f"{matiere}::{chapitre['titre']}" if matiere else chapitre["titre"]   # « :: » = sous-deck Anki
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"anki_chapitre_{chapitre_id}.apkg"
    chemin.write_bytes(construire_paquet(deck, cartes))
    return {"deck": deck, "nombre_cartes": len(cartes), "fichier": str(chemin)}
