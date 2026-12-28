"""Index vectoriel du corpus (tâche 63) : embeddings locaux + ChromaDB.

Groq ne calcule pas d'embeddings : on utilise un petit modèle multilingue en local
(intfloat/multilingual-e5-small, ~470 Mo, téléchargé une seule fois puis gardé en cache).
Ce modèle demande un préfixe : « passage: » devant les morceaux, « query: » devant les questions.

L'index est rangé dans data/index/ (ignoré par Git) : chacun le reconstruit avec
python -m scripts.indexer. La recherche hybride avec citations viendra à la tâche 65 ;
ici, search() sert à vérifier que l'index répond.
"""
from pathlib import Path
from typing import Protocol

import chromadb
from chromadb.config import Settings

import config
from rag.ingestion import Chunk

BATCH_SIZE = 64


class Embedder(Protocol):
    """Ce qu'il faut pour transformer du texte en vecteurs (le vrai modèle ou un faux en test)."""
    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class E5Embedder:
    """Le modèle multilingual-e5, chargé seulement au premier usage (c'est long)."""

    def __init__(self, model_name: str = config.EMBEDDING_MODEL):
        self.model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer   # import lourd : seulement si besoin
            self._model = SentenceTransformer(self.model_name, device="cpu")
        return self._model

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        vectors = self._load().encode([f"passage: {t}" for t in texts], batch_size=BATCH_SIZE,
                                      normalize_embeddings=True)
        return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        return self._load().encode(f"query: {text}", normalize_embeddings=True).tolist()


def _client(path: Path) -> chromadb.ClientAPI:
    # Pas de télémétrie : rien ne part vers ChromaDB
    return chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))


def build_index(chunks: list[Chunk], embedder: Embedder, path: Path | None = None) -> int:
    """Reconstruit l'index de zéro avec ces morceaux. Renvoie le nombre de morceaux rangés."""
    client = _client(Path(path or config.INDEX_DIR))
    if config.INDEX_COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(config.INDEX_COLLECTION)   # de zéro : pas de vieux morceaux qui traînent
    collection = client.create_collection(config.INDEX_COLLECTION, metadata={"hnsw:space": "cosine"},
                                          embedding_function=None)
    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start:start + BATCH_SIZE]
        collection.add(
            ids=[c.id for c in batch],
            documents=[c.text for c in batch],
            metadatas=[c.metadata for c in batch],
            embeddings=embedder.embed_passages([c.text for c in batch]),
        )
    return collection.count()


def search(query: str, embedder: Embedder, n_results: int = 5, level: str | None = None,
           doc_type: str | None = None, path: Path | None = None) -> list[dict]:
    """Les morceaux les plus proches de la question, avec leur source et leur score (1 = identique)."""
    collection = _client(Path(path or config.INDEX_DIR)).get_collection(config.INDEX_COLLECTION,
                                                                        embedding_function=None)
    filters = [{key: value} for key, value in (("level", level), ("type", doc_type)) if value]
    where = filters[0] if len(filters) == 1 else ({"$and": filters} if filters else None)
    result = collection.query(query_embeddings=[embedder.embed_query(query)], n_results=n_results,
                              where=where)
    return [
        {"id": id_, "text": text, "metadata": metadata, "score": round(1 - distance, 3)}
        for id_, text, metadata, distance in zip(result["ids"][0], result["documents"][0],
                                                 result["metadatas"][0], result["distances"][0])
    ]