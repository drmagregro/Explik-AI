"""Outil de vidéos YouTube conseillées, appelé par l'agent Lecture (tâche 61).

Les liens viennent toujours de l'API YouTube Data, jamais du modèle : un LLM qui
« se souvient » d'une vidéo invente souvent son lien.
Sans clé YOUTUBE_API_KEY, l'outil répond qu'il est indisponible au lieu de planter.
"""
import html
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

import certifi

import config
from tools import Outil

URL_RECHERCHE = "https://www.googleapis.com/youtube/v3/search"
# Certificats de certifi : le Python de python.org sur macOS n'en trouve aucun tout seul,
# et la connexion HTTPS échoue (CERTIFICATE_VERIFY_FAILED)
CONTEXTE_SSL = ssl.create_default_context(cafile=certifi.where())

MOTIF_LIEN_YOUTUBE = re.compile(r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/[^\s)\]>\"]+")
AVERTISSEMENT_LIENS = ("⚠️ J'ai retiré des vidéos que je n'avais pas vérifiées sur YouTube. "
                       "Redemande-moi des vidéos pour lancer une vraie recherche.")


def construire_url(notion: str, niveau: str = "") -> str:
    """URL de recherche : vidéos en français, contenu filtré pour un public scolaire."""
    requete = " ".join(partie for partie in (notion.strip(), "cours", niveau.strip()) if partie)
    parametres = {
        "part": "snippet",
        "type": "video",
        "q": requete,
        "maxResults": config.YOUTUBE_NOMBRE_VIDEOS,
        "relevanceLanguage": "fr",
        "regionCode": "FR",
        "safeSearch": "strict",
        "key": config.YOUTUBE_API_KEY,
    }
    return f"{URL_RECHERCHE}?{urllib.parse.urlencode(parametres)}"


def lire_videos(reponse: dict) -> list[dict]:
    """Garde de la réponse de l'API le titre, la chaîne et un lien qui ouvre la vidéo."""
    videos = []
    for element in reponse.get("items", []):
        identifiant = element.get("id", {}).get("videoId")
        snippet = element.get("snippet", {})
        if not identifiant:
            continue
        videos.append({
            # L'API renvoie les titres avec des entités HTML : « l&#39;ADN »
            "titre": html.unescape(snippet.get("title", "")),
            "chaine": html.unescape(snippet.get("channelTitle", "")),
            "url": f"https://www.youtube.com/watch?v={identifiant}",
        })
    return videos


def chercher_videos(notion: str, niveau: str = "") -> dict:
    """Cherche des vidéos sur une notion. Les erreurs sont renvoyées au modèle, jamais levées.

    Les messages d'erreur sont fixes : l'URL contient la clé, on ne l'affiche jamais.
    """
    if not config.YOUTUBE_API_KEY:
        return {"erreur": "Recherche de vidéos indisponible : la clé YOUTUBE_API_KEY n'est pas configurée."}
    if not notion.strip():
        return {"erreur": "Indique la notion à chercher."}
    try:
        with urllib.request.urlopen(construire_url(notion, niveau), context=CONTEXTE_SSL,
                                    timeout=config.YOUTUBE_TIMEOUT_SECONDES) as reponse:
            donnees = json.load(reponse)
    except urllib.error.HTTPError as erreur:
        if erreur.code == 403:
            return {"erreur": "Quota YouTube atteint ou clé refusée : réessaie demain."}
        return {"erreur": f"YouTube a refusé la recherche (erreur {erreur.code})."}
    except (urllib.error.URLError, TimeoutError):
        return {"erreur": "Impossible de joindre YouTube. Vérifie ta connexion internet."}
    except json.JSONDecodeError:
        return {"erreur": "Réponse de YouTube illisible."}

    videos = lire_videos(donnees)
    if not videos:
        return {"info": f"Aucune vidéo trouvée pour « {notion} »."}
    return {"notion": notion, "videos": videos}


def retirer_liens_inventes(texte: str, appels: list) -> str:
    """Garantie dans le code : un lien YouTube qui ne vient pas de chercher_videos est retiré.

    Le prompt interdit d'inventer des liens, mais le modèle ne le respecte pas toujours
    (ex. « youtube.com/watch?v=exemple1 »). On retire la ligne entière : un titre
    inventé ne doit pas rester sans son lien.
    appels : les AppelOutil de la boucle ; on cherche les liens dans les résultats de
    chercher_videos (par expression régulière, ce qui marche même si le résultat a été tronqué).
    """
    verifies = {lien for appel in appels if appel.nom == "chercher_videos"
                for lien in MOTIF_LIEN_YOUTUBE.findall(appel.resultat)}
    lignes = texte.splitlines()
    gardees = [ligne for ligne in lignes
               if all(lien in verifies for lien in MOTIF_LIEN_YOUTUBE.findall(ligne))]
    if len(gardees) == len(lignes):
        return texte
    return "\n".join(gardees).rstrip() + "\n\n" + AVERTISSEMENT_LIENS


def creer_outil_videos() -> Outil:
    return Outil(
        "chercher_videos",
        "Cherche sur YouTube 2 ou 3 vidéos en français qui expliquent une notion de cours. "
        "Renvoie leur titre, leur chaîne et leur lien : ne propose jamais d'autre lien que ceux-là.",
        {"type": "object",
         "properties": {
             "notion": {"type": "string",
                        "description": "La notion précise, avec sa matière si utile "
                                       "(ex. « méiose brassage génétique SVT »)."},
             "niveau": {"type": "string",
                        "description": "La classe de l'élève si elle est connue (ex. « Terminale »)."},
         },
         "required": ["notion"]},
        chercher_videos,
    )
