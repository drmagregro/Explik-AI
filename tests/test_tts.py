"""Tests de la synthèse vocale, sans réseau. Lancer : python -m unittest tests.test_tts -v"""
import os
import unittest
from unittest.mock import patch

import aiohttp

os.environ.setdefault("GROQ_API_KEY", "gsk_cle_de_test")

from services.tts import ErreurSynthese, ServiceTTS, nettoyer_pour_oral


class FausseCommunication:
    """Remplace edge_tts.Communicate : renvoie des morceaux d'audio sans appeler Microsoft."""
    textes = []

    def __init__(self, texte, voix, **options):
        FausseCommunication.textes.append(texte)

    def stream_sync(self):
        yield {"type": "WordBoundary"}
        yield {"type": "audio", "data": b"ID3"}
        yield {"type": "audio", "data": b"mp3"}


class TestTTS(unittest.TestCase):
    def test_nettoyage_du_markdown(self):
        texte = "## La cellule 🌱\n- Elle a un **noyau**\n- Voir [ce cours](https://x.fr)\n\n---\nBravo !"
        oral = nettoyer_pour_oral(texte)
        self.assertEqual(oral, "La cellule. Elle a un noyau. Voir ce cours. Bravo !")

    def test_code_retire(self):
        self.assertEqual(nettoyer_pour_oral("Exemple :\n```python\nprint(1)\n```\nFin."), "Exemple : Fin.")

    @patch("services.tts.edge_tts.Communicate", FausseCommunication)
    def test_synthese_assemble_l_audio(self):
        resultat = ServiceTTS().synthetiser("**Bonjour** Léa")
        self.assertEqual(resultat.audio, b"ID3mp3")
        self.assertEqual(FausseCommunication.textes[-1], "Bonjour Léa.")   # nettoyé avant l'envoi

    def test_texte_vide(self):
        with self.assertRaises(ErreurSynthese):
            ServiceTTS().synthetiser("😊 ---")

    def test_pas_de_reseau(self):
        class SansReseau(FausseCommunication):
            def stream_sync(self):
                raise aiohttp.ClientConnectionError("DNS")
                yield

        with patch("services.tts.edge_tts.Communicate", SansReseau):
            with self.assertRaisesRegex(ErreurSynthese, "connexion"):
                ServiceTTS().synthetiser("Bonjour.")


if __name__ == "__main__":
    unittest.main()