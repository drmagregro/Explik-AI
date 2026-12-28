import os
from pathlib import Path

from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parent


load_dotenv(ROOT_DIR / ".env")


def _cle_obligatoire(nom: str) -> str:
    """Renvoie la variable d'environnement, ou arrête avec un message clair."""
    valeur = os.getenv(nom)
    if not valeur:
        raise RuntimeError(
            f"La variable {nom} est absente. "
            "Copie .env.example en .env, puis colle ta clé dedans."
        )
    return valeur


GROQ_API_KEY = _cle_obligatoire("GROQ_API_KEY")
# Facultative : sans elle, le coach fonctionne mais ne propose pas de vidéos
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")

LLM_MODEL = "openai/gpt-oss-120b"
VISION_MODEL = "qwen/qwen3.8-27b"   

TEMPERATURE = 0.7
MAX_TOKENS = 1024
MAX_ECHANGES_HISTORIQUE = 50   
REASONING_EFFORT = "low"   


PARAMETRES_RAISONNEMENT = {
    "openai/gpt-oss-120b": {"reasoning_effort": REASONING_EFFORT, "include_reasoning": False},
    "qwen/qwen3.8-27b": {"reasoning_effort": REASONING_EFFORT, "reasoning_format": "hidden"},
}

LLM_TIMEOUT_SECONDES = 30

# Transcription vocale (Whisper chez Groq)
STT_MODEL = "whisper-large-v3-turbo"
STT_LANGUE = "fr"
STT_TIMEOUT_SECONDES = 30
AUDIO_FREQUENCE_HZ = 16000

# Synthèse vocale (edge-tts : gratuit, sans clé). Autres voix : fr-FR-HenriNeural,
# fr-FR-VivienneMultilingualNeural (liste complète : edge-tts --list-voices)
TTS_VOIX = "fr-FR-DeniseNeural"
TTS_VITESSE = "+0%"          # "+15%" pour parler plus vite, "-10%" plus lentement
TTS_TIMEOUT_SECONDES = 30
# Vidéos conseillées (API YouTube Data : une recherche coûte 100 unités sur 10 000 par jour)
YOUTUBE_NOMBRE_VIDEOS = 3
YOUTUBE_TIMEOUT_SECONDES = 10

IMAGE_COTE_MAX = 1600       
IMAGE_QUALITE_JPEG = 85    

# Boucle agentique (tool calling)
MAX_TOURS_AGENT = 5   # appels d'outils au maximum avant de forcer une réponse finale
CONTEXTE_AGENT_ECHANGES = 3   # derniers échanges transmis à un agent quand l'orchestrateur lui délègue
PROMPTS_DIR = ROOT_DIR / "prompts"
DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "coach.db"

# Corpus officiel pour le RAG (tâche 62) : le catalogue est dans Git, les PDF non
SOURCES_CATALOG = ROOT_DIR / "sources" / "catalog.yaml"
SOURCES_DIR = DATA_DIR / "sources"

# RAG (tâche 63) : découpage des PDF, embeddings locaux, index ChromaDB
INDEX_DIR = DATA_DIR / "index"
INDEX_COLLECTION = "svt"
EMBEDDING_MODEL = "intfloat/multilingual-e5-small"
CHUNK_MIN_WORDS = 300
CHUNK_MAX_WORDS = 500
CHUNK_OVERLAP_WORDS = 50