"""Ajout de cours en photo (tâche 20) : une photo de page devient un chapitre en base.

Une seule logique, deux points d'entrée (comme les fiches et les flashcards) :
- la page Documents appelle directement ImportateurCours.importer() ;
- dans le chat, l'agent Lecture appelle l'outil importer_cours (tools/cours.py).

La photo du chat ne peut pas passer par les arguments d'un outil (le modèle n'écrit que du
texte). L'interface la dépose donc dans PHOTO_JOINTE le temps de la réponse, et les outils
viennent l'y chercher.
"""
import json
from contextvars import ContextVar

import config
from coach.securite import detecter_injection
from services.erreurs import ErreurService
from services.images import ServiceImage
from services.llm import ServiceLLM
from storage.database import BaseDeDonnees

# La photo jointe au message en cours de traitement (octets JPEG), ou None.
# ContextVar plutôt qu'une variable globale : Streamlit traite chaque session dans son propre
# fil d'exécution, donc deux élèves connectés en même temps ne voient jamais la photo de l'autre.
PHOTO_JOINTE: ContextVar[bytes | None] = ContextVar("photo_jointe", default=None)


def lire_cours(texte: str) -> dict:
    """Valide la sortie JSON du modèle vision. Lève ValueError si elle est inutilisable."""
    texte = texte.strip()
    if texte.startswith("```"):   # le modèle ajoute parfois un bloc de code markdown
        texte = texte.strip("`").removeprefix("json").strip()
    donnees = json.loads(texte)
    if not isinstance(donnees, dict):
        raise ValueError("Un objet JSON est attendu.")
    notions = donnees.get("notions") or []
    incertains = donnees.get("passages_incertains") or []
    if not isinstance(notions, list) or not isinstance(incertains, list):
        raise ValueError("notions et passages_incertains doivent être des listes.")
    return {
        "titre": str(donnees.get("titre") or "").strip(),
        "texte": str(donnees.get("texte") or "").strip(),
        "notions": [str(n).strip() for n in notions if str(n).strip()],
        "passages_incertains": [str(p).strip() for p in incertains if str(p).strip()],
    }


class ImportateurCours:

    def __init__(self, service_vision: ServiceLLM | None = None, base: BaseDeDonnees | None = None):
        self.service_vision = service_vision or ServiceLLM.vision()
        self.base = base or BaseDeDonnees()

    def lire_photo(self, photo: bytes) -> dict:
        """Envoie une photo au modèle vision et renvoie le cours lu (titre, texte, notions…).

        Le JSON est validé ; s'il est mal formé, on relance une fois, puis on signale.
        """
        consigne = (config.PROMPTS_DIR / "import_cours.md").read_text(encoding="utf-8")
        message = {"role": "user", "content": [
            {"type": "text", "text": consigne},
            {"type": "image_url", "image_url": {"url": ServiceImage.vers_data_url(photo)}},
        ]}
        for essai in (1, 2):
            brut = self.service_vision.generer([message], temperature=0).texte
            try:
                return lire_cours(brut)
            except ValueError as erreur:   # json.JSONDecodeError en est un
                if essai == 2:
                    raise ErreurService("Le modèle n'a pas réussi à lire cette photo. "
                                        "Réessaie, si possible avec une photo plus nette.") from erreur

    def importer(self, photos: list[bytes], matiere: str, titre: str = "") -> dict:
        """Lit une ou plusieurs photos (les pages d'un même chapitre) et enregistre le chapitre.

        Renvoie le chapitre créé : id, matière, titre, notions, nombre de caractères lus et
        passages incertains. Le texte du cours n'est pas renvoyé : il est en base, et l'agent
        le relira avec lire_chapitre s'il en a besoin.
        """
        if not photos:
            raise ErreurService("Aucune photo à importer.")
        if not matiere.strip():
            raise ErreurService("Indique la matière du cours.")

        pages = [self.lire_photo(photo) for photo in photos]
        texte = "\n\n".join(page["texte"] for page in pages if page["texte"])
        if not texte:
            raise ErreurService("Je n'ai trouvé aucun texte de cours sur cette photo.")
        titre = titre.strip() or next((p["titre"] for p in pages if p["titre"]), "Nouveau chapitre")

        matiere_id = self.base.ajouter_matieres([matiere])[0]   # pas de doublon de matière
        ordre = len(self.base.lister_chapitres(matiere_id)) + 1   # le nouveau chapitre en dernier
        chapitre_id = self.base.ajouter_chapitre(matiere_id, titre, texte, ordre=ordre)

        notions = []
        for page in pages:
            for nom in page["notions"]:
                if nom.lower() not in (n.lower() for n in notions):   # UNIQUE en base
                    notions.append(nom)
                    self.base.ajouter_notion(chapitre_id, nom)

        return {
            "chapitre_id": chapitre_id,
            "matiere": matiere.strip(),
            "titre": titre,
            "notions": notions,
            "caracteres_lus": len(texte),
            "passages_incertains": [p for page in pages for p in page["passages_incertains"]],
            # Phrases qui ressemblent à une consigne : gardées dans le cours, mais signalées
            "consignes_ignorees": detecter_injection(texte),
        }

    def analyser_photo(self, photo: bytes, question: str) -> str:
        """Répond à une question sur une photo, sans rien enregistrer (comportement de la tâche 8)."""
        message = {"role": "user", "content": [
            {"type": "text", "text": question},
            {"type": "image_url", "image_url": {"url": ServiceImage.vers_data_url(photo)}},
        ]}
        return self.service_vision.generer([message]).texte.strip()