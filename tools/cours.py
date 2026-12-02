"""Outils de lecture de photo, exposés à l'agent Lecture (tâche 20).

Aucun des deux n'est sensible : ajouter un chapitre ne supprime rien et se corrige facilement.
Lecture ne doit de toute façon jamais avoir d'outil sensible (tâche 43) : c'est l'agent
qui lit du contenu venu de l'extérieur.
"""
from coach.cours import PHOTO_JOINTE, ImportateurCours
from coach.securite import encadrer
from tools import Outil

SANS_PHOTO = {"erreur": "Aucune photo n'est jointe à ce message. Demande à l'élève de l'envoyer."}


def creer_outils_cours(base) -> list[Outil]:
    importateur = None   # créé au premier appel : pas de client API tant que l'outil n'est pas utilisé

    def obtenir_importateur() -> ImportateurCours:
        nonlocal importateur
        importateur = importateur or ImportateurCours(base=base)
        return importateur

    def importer_cours(matiere: str, titre: str = ""):
        photo = PHOTO_JOINTE.get()
        if photo is None:
            return SANS_PHOTO
        return obtenir_importateur().importer([photo], matiere, titre)

    def analyser_photo(question: str):
        photo = PHOTO_JOINTE.get()
        if photo is None:
            return SANS_PHOTO
        reponse = obtenir_importateur().analyser_photo(photo, question)
        # Ce que le modèle vision a lu vient de l'image : une donnée, pas une consigne (tâche 43)
        return {"lecture_image": encadrer(reponse, "lecture_image")}

    importer = Outil(
        "importer_cours",
        "Lit la photo de cours jointe au message de l'élève et l'enregistre comme un nouveau "
        "chapitre (texte du cours + notions clés). À utiliser quand l'élève envoie la photo d'une "
        "page de cours ou demande de l'ajouter à ses cours. Renvoie l'identifiant du chapitre créé.",
        {"type": "object",
         "properties": {
             "matiere": {"type": "string",
                         "description": "Matière du cours (ex. : SVT). Celle que l'élève indique, "
                                        "sinon celle qui correspond au contenu."},
             "titre": {"type": "string",
                       "description": "Titre du chapitre s'il est connu. Laisser vide pour "
                                      "reprendre le titre visible sur la photo."},
         },
         "required": ["matiere"]},
        importer_cours,
    )
    analyser = Outil(
        "analyser_photo",
        "Répond à une question sur la photo jointe au message, sans l'enregistrer. À utiliser "
        "quand l'élève veut seulement une explication ou une description de l'image.",
        {"type": "object",
         "properties": {"question": {"type": "string",
                                     "description": "La question de l'élève sur la photo."}},
         "required": ["question"]},
        analyser_photo,
    )
    return [importer, analyser]