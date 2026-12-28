"""Génération du programme de révision (tâche 26).

Tout le calcul est en Python, sans LLM : à données égales, le programme est identique,
donc testable. Pour chaque chapitre : fiche → flashcards → QCM, puis un examen blanc par
chapitre dans le dernier tour avant l'échéance. Les chapitres les plus difficiles et les
plus fragiles passent en premier.
"""
from datetime import date, timedelta

from services.erreurs import ErreurService
from storage.database import BaseDeDonnees

SEUIL_FRAGILE = 0.6          # une notion sous 60 % de réussite est fragile
DUREE_MIN, DUREE_MAX = 25, 50   # minutes d'une séance
DUREE_EXAMEN = DUREE_MAX
NB_PROCHAINES = 7            # séances détaillées renvoyées au modèle

# Du programme complet au plus léger : on prend le premier qui tient avant l'échéance
FORMULES = [
    ("fiche", "flashcards", "quiz", "examen"),
    ("fiche", "flashcards", "quiz"),
    ("fiche", "quiz"),
    ("quiz",),
]


def _duree(activite: str, difficulte: int) -> int:
    if activite == "examen":
        return DUREE_EXAMEN
    return max(DUREE_MIN, min(DUREE_MAX, 20 + 5 * difficulte))   # 25 min (facile) à 45 min (difficile)


def _fragiles(base: BaseDeDonnees, chapitre_id: int) -> list[str]:
    return [n["nom"] for n in base.taux_reussite_par_notion(chapitre_id)
            if n["nb_reponses"] and n["taux_reussite"] < SEUIL_FRAGILE]


def _ordonner(base: BaseDeDonnees) -> list[dict]:
    """Chapitres par priorité décroissante : difficulté × (1 + part de notions fragiles)."""
    chapitres = []
    for c in base.lister_chapitres():
        notions = base.lister_notions(c["id"])
        fragiles = _fragiles(base, c["id"])
        poids = c["difficulte"] * (1 + len(fragiles) / max(len(notions), 1))
        chapitres.append({**c, "notions_fragiles": fragiles, "poids": poids})
    return sorted(chapitres, key=lambda c: (-c["poids"], c["ordre"], c["id"]))


def _placer(sequence: list[dict], jours: list[date], minutes_par_jour: int) -> list[dict] | None:
    """Range les séances dans l'ordre, jour après jour, sans jamais dépasser le temps du jour.

    Renvoie None si tout ne tient pas avant l'échéance.
    """
    placees, jour, reste = [], 0, minutes_par_jour
    for seance in sequence:
        duree = min(seance["duree_minutes"], minutes_par_jour)
        if duree > reste:
            jour, reste = jour + 1, minutes_par_jour
        if jour >= len(jours):
            return None
        placees.append({**seance, "duree_minutes": duree, "date": jours[jour].isoformat()})
        reste -= duree
    return placees


def generer_programme(base: BaseDeDonnees, aujourdhui: date | None = None) -> dict:
    """Calcule le programme, remplace l'ancien en base et renvoie un résumé."""
    aujourdhui = aujourdhui or date.today()
    profil = base.obtenir_profil()
    if not profil or not profil["echeance"] or not profil["minutes_par_jour"]:
        raise ErreurService("Il faut l'échéance et le temps disponible par jour : "
                            "renseigne ton profil pour que je prépare le programme.")
    try:
        echeance = date.fromisoformat(profil["echeance"])
    except ValueError as erreur:
        raise ErreurService(f"L'échéance « {profil['echeance']} » est illisible (AAAA-MM-JJ attendu).") from erreur
    nb_jours = (echeance - aujourdhui).days
    if nb_jours < 1:
        raise ErreurService("L'échéance est déjà passée ou c'est aujourd'hui : "
                            "impossible de planifier des séances avant.")
    chapitres = _ordonner(base)
    if not chapitres:
        raise ErreurService("Aucun chapitre à réviser : importe un cours d'abord.")

    jours = [aujourdhui + timedelta(days=i) for i in range(nb_jours)]   # l'échéance elle-même est exclue
    minutes = int(profil["minutes_par_jour"])
    placees, formule = None, None
    for formule in FORMULES:
        sequence = [{"chapitre": c, "activite": a, "duree_minutes": _duree(a, c["difficulte"])}
                    for c in chapitres for a in formule if a != "examen"]
        sequence += [{"chapitre": c, "activite": "examen", "duree_minutes": _duree("examen", c["difficulte"])}
                     for c in chapitres if "examen" in formule]
        placees = _placer(sequence, jours, minutes)
        if placees is not None:
            break
    complet = placees is not None
    if not complet:   # même le plus léger ne tient pas : on planifie ce qui tient, et on le dit
        placees = _placer_partiel(sequence, jours, minutes)

    base.remplacer_programme([(s["activite"], s["chapitre"]["id"], s["date"], s["duree_minutes"])
                              for s in placees])
    couverts = {s["chapitre"]["id"] for s in placees}
    return {
        "echeance": profil["echeance"],
        "jours_disponibles": nb_jours,
        "minutes_par_jour": minutes,
        "formule": list(formule),
        "complet": complet,
        "nb_seances": len(placees),
        "minutes_total": sum(s["duree_minutes"] for s in placees),
        "chapitres": [{"chapitre": c["titre"], "difficulte": c["difficulte"],
                       "notions_fragiles": c["notions_fragiles"],
                       "seances": [f"{s['date']} {s['activite']} ({s['duree_minutes']} min)"
                                   for s in placees if s["chapitre"]["id"] == c["id"]]}
                      for c in chapitres],
        "non_couverts": [c["titre"] for c in chapitres if c["id"] not in couverts],
    }


def _placer_partiel(sequence: list[dict], jours: list[date], minutes_par_jour: int) -> list[dict]:
    """Comme _placer, mais s'arrête quand l'échéance est atteinte au lieu d'échouer."""
    placees = []
    for n in range(len(sequence), 0, -1):
        essai = _placer(sequence[:n], jours, minutes_par_jour)
        if essai is not None:
            return essai
    return placees
