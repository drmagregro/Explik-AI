"""Tests des vidéos conseillées, sans réseau. Lancer : python -m unittest tests.test_videos -v"""
import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch

os.environ.setdefault("GROQ_API_KEY", "gsk_cle_de_test")

import config
from services.llm import AppelOutil
from tools import choisir_outils
from tools.videos import (AVERTISSEMENT_LIENS, chercher_videos, construire_url, lire_videos,
                          retirer_liens_inventes)

CLE_TEST = "cle_youtube_de_test"

REPONSE_API = {"items": [
    {"id": {"videoId": "abc123"},
     "snippet": {"title": "La méiose et l&#39;ADN", "channelTitle": "SVT Facile"}},
    {"id": {"channelId": "pas_une_video"}, "snippet": {"title": "Une chaîne"}},
    {"id": {"videoId": "def456"},
     "snippet": {"title": "Brassage génétique", "channelTitle": "Prof &amp; Co"}},
]}


def fausse_reponse(donnees: dict):
    """Imite la réponse de urlopen (utilisée avec « with »)."""
    return io.BytesIO(json.dumps(donnees).encode())


@patch.object(config, "YOUTUBE_API_KEY", CLE_TEST)
class TestVideos(unittest.TestCase):

    def test_url_contient_la_notion_et_les_filtres(self):
        url = construire_url("méiose", "Terminale")
        self.assertIn("q=m%C3%A9iose+cours+Terminale", url)
        self.assertIn("relevanceLanguage=fr", url)
        self.assertIn("safeSearch=strict", url)
        self.assertIn("type=video", url)

    def test_lire_videos_garde_les_videos_et_decode_les_titres(self):
        videos = lire_videos(REPONSE_API)
        self.assertEqual(len(videos), 2)   # la chaîne (sans videoId) est ignorée
        self.assertEqual(videos[0]["titre"], "La méiose et l'ADN")
        self.assertEqual(videos[1]["chaine"], "Prof & Co")
        self.assertEqual(videos[0]["url"], "https://www.youtube.com/watch?v=abc123")

    def test_les_liens_viennent_de_l_api(self):
        with patch("urllib.request.urlopen", return_value=fausse_reponse(REPONSE_API)):
            resultat = chercher_videos("méiose", "Terminale")
        self.assertEqual([v["url"] for v in resultat["videos"]],
                         ["https://www.youtube.com/watch?v=abc123",
                          "https://www.youtube.com/watch?v=def456"])

    def test_aucune_video(self):
        with patch("urllib.request.urlopen", return_value=fausse_reponse({"items": []})):
            self.assertIn("info", chercher_videos("notion introuvable"))

    def test_quota_atteint_sans_reveler_la_cle(self):
        erreur = urllib.error.HTTPError(construire_url("x"), 403, "Forbidden", None, None)
        with patch("urllib.request.urlopen", side_effect=erreur):
            resultat = chercher_videos("méiose")
        self.assertIn("Quota", resultat["erreur"])
        self.assertNotIn(CLE_TEST, json.dumps(resultat))

    def test_pas_de_reseau(self):
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("hors ligne")):
            self.assertIn("connexion", chercher_videos("méiose")["erreur"])

    def test_sans_cle_l_outil_ne_plante_pas(self):
        with patch.object(config, "YOUTUBE_API_KEY", ""), \
                patch("urllib.request.urlopen") as appel:
            resultat = chercher_videos("méiose")
        self.assertIn("YOUTUBE_API_KEY", resultat["erreur"])
        appel.assert_not_called()

    def test_outil_disponible_pour_les_agents(self):
        outil, = choisir_outils("chercher_videos")
        self.assertEqual(outil.parametres["required"], ["notion"])
        self.assertFalse(outil.sensible)


class TestLiensInventes(unittest.TestCase):
    """Le code retire tout lien YouTube que chercher_videos n'a pas renvoyé."""

    VRAI = "https://www.youtube.com/watch?v=abc123"
    INVENTE = "https://www.youtube.com/watch?v=exemple1"

    def recherche(self, *liens):
        resultat = json.dumps({"videos": [{"titre": "t", "url": lien} for lien in liens]})
        return AppelOutil("chercher_videos", '{"notion": "mitose"}', resultat)

    def test_lien_verifie_garde(self):
        texte = f"Voici :\n- [Mitose]({self.VRAI}) – SVT Facile"
        self.assertEqual(retirer_liens_inventes(texte, [self.recherche(self.VRAI)]), texte)

    def test_lien_invente_retire_avec_sa_ligne(self):
        texte = f"Voici :\n- [Vraie]({self.VRAI}) – A\n- [Fausse]({self.INVENTE}) – B\nBonne révision"
        resultat = retirer_liens_inventes(texte, [self.recherche(self.VRAI)])
        self.assertIn(self.VRAI, resultat)
        self.assertNotIn(self.INVENTE, resultat)
        self.assertNotIn("Fausse", resultat)
        self.assertIn(AVERTISSEMENT_LIENS, resultat)

    def test_sans_recherche_tout_lien_youtube_est_retire(self):
        texte = f"Regarde [ça](https://youtu.be/xyz) !"
        self.assertNotIn("youtu.be", retirer_liens_inventes(texte, []))

    def test_les_autres_liens_ne_sont_pas_touches(self):
        texte = "Voir https://eduscol.education.fr/programme"
        self.assertEqual(retirer_liens_inventes(texte, []), texte)

    def test_resultat_tronque_encore_lu(self):
        appel = AppelOutil("chercher_videos", "{}", '{"videos": [{"url": "' + self.VRAI + '"}, {"ti')
        texte = f"- [Mitose]({self.VRAI})"
        self.assertEqual(retirer_liens_inventes(texte, [appel]), texte)


if __name__ == "__main__":
    unittest.main()
