"""Synthèse vocale (text-to-speech) : lit les réponses du coach à voix haute.

On utilise edge-tts, les voix en ligne de Microsoft Edge : gratuites, sans clé ni compte,
et une vraie voix française. Groq ne parle pas français, et Together demande une carte.
Limite : ce service n'est pas officiel, Microsoft peut le changer. Comme tout passe par
ce fichier, changer de fournisseur ne toucherait ni app.py ni le reste du code.
"""
import re
import time
from dataclasses import dataclass

import aiohttp
import edge_tts

import config
from services.erreurs import ErreurService


class ErreurSynthese(ErreurService):
    """La réponse n'a pas pu être lue à voix haute. Le message est prêt à afficher."""


@dataclass
class Synthese:
    audio: bytes            # MP3
    duree_secondes: float   # temps de génération, utile pour le mode tout vocal (tâche 11)


def nettoyer_pour_oral(texte: str) -> str:
    """Retire ce qui se lit mal à voix haute : markdown, code, liens, emojis."""
    texte = re.sub(r"```.*?```", " ", texte, flags=re.DOTALL)                 # blocs de code
    texte = re.sub(r"`([^`]*)`", r"\1", texte)                                # code en ligne
    texte = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", texte)                  # liens et images
    texte = re.sub(r"^\s{0,3}#{1,6}\s*", "", texte, flags=re.MULTILINE)       # titres
    texte = re.sub(r"^\s*([-*+]|\d+[.)])\s+", "", texte, flags=re.MULTILINE)  # puces
    texte = re.sub(r"^\s*[-*_]{3,}\s*$", "", texte, flags=re.MULTILINE)       # séparateurs ---
    texte = re.sub(r"[*_~|>#]", "", texte)                                    # gras, italique, tableaux
    texte = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", texte)  # emojis
    lignes = [ligne.strip() for ligne in texte.splitlines() if ligne.strip()]
    # une ligne sans ponctuation finale (titre, puce) devient une phrase : la voix fait une pause
    lignes = [ligne if ligne[-1] in ".!?…:;," else ligne + "." for ligne in lignes]
    return " ".join(lignes)


class ServiceTTS:

    def __init__(self, voix: str | None = None):
        self.voix = voix or config.TTS_VOIX

    def synthetiser(self, texte: str) -> Synthese:
        """Renvoie le texte lu à voix haute, en MP3."""
        texte = nettoyer_pour_oral(texte)
        if not texte:
            raise ErreurSynthese("Rien à lire dans cette réponse.")

        debut = time.perf_counter()
        audio = bytearray()
        try:
            # edge-tts découpe lui-même les textes longs : une réponse entière passe d'un coup
            communication = edge_tts.Communicate(
                texte, self.voix, rate=config.TTS_VITESSE,
                receive_timeout=config.TTS_TIMEOUT_SECONDES,
            )
            for morceau in communication.stream_sync():
                if morceau["type"] == "audio":
                    audio += morceau["data"]
        except (aiohttp.ClientError, TimeoutError) as erreur:
            raise ErreurSynthese("Impossible de joindre le service de voix. "
                                 "Vérifie ta connexion internet.") from erreur
        except edge_tts.exceptions.EdgeTTSException as erreur:
            raise ErreurSynthese("La lecture à voix haute a échoué. Réessaie.") from erreur
        if not audio:
            raise ErreurSynthese("Le service de voix n'a renvoyé aucun son.")
        return Synthese(audio=bytes(audio), duree_secondes=time.perf_counter() - debut)


if __name__ == "__main__":
    # Test hors Streamlit : python -m services.tts  (crée test_voix.mp3 à écouter)
    resultat = ServiceTTS().synthetiser("## Bonjour 😊\n- Je suis ton **coach** de révision.\n- On s'y met ?")
    with open("test_voix.mp3", "wb") as fichier:
        fichier.write(resultat.audio)
    print(f"test_voix.mp3 créé ({len(resultat.audio)} octets, {resultat.duree_secondes:.1f} s)")