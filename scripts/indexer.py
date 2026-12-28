"""Reconstruit l'index du RAG dans data/index/ (tâche 63).

Lancer depuis la racine du projet, après python -m scripts.download_sources :
    python -m scripts.indexer

La première fois, le modèle d'embeddings (~470 Mo) est téléchargé puis gardé en cache.
À la fin, une recherche de contrôle (« méiose brassage ») montre les premiers passages trouvés.
"""
import time

import config
from rag.catalog import read_catalog
from rag.index import E5Embedder, build_index, search
from rag.ingestion import ingest_all

CHECK_QUERY = "méiose brassage"


def rebuild_index(embedder=None) -> dict:
    """Lit les PDF, les découpe, calcule les embeddings et range tout. Renvoie un bilan."""
    embedder = embedder or E5Embedder()
    started = time.perf_counter()
    chunks, missing = ingest_all(read_catalog())
    if not chunks:
        raise SystemExit("Aucun PDF trouvé dans data/sources/ : lance d'abord "
                         "python -m scripts.download_sources")
    count = build_index(chunks, embedder)
    by_level = {}
    for chunk in chunks:
        by_level[chunk.metadata["level"]] = by_level.get(chunk.metadata["level"], 0) + 1
    return {
        "chunks": count,
        "by_level": by_level,
        "missing": [s.id for s in missing],
        "seconds": round(time.perf_counter() - started, 1),
        "check": search(CHECK_QUERY, embedder, n_results=3),
    }


if __name__ == "__main__":
    report = rebuild_index()
    print(f"{report['chunks']} morceaux indexés dans {config.INDEX_DIR} en {report['seconds']} s")
    for level, count in sorted(report["by_level"].items()):
        print(f"  {level} : {count}")
    if report["missing"]:
        print(f"⚠️ PDF manquants (non indexés) : {', '.join(report['missing'])}")
    print(f"\nRecherche de contrôle « {CHECK_QUERY} » :")
    for hit in report["check"]:
        meta = hit["metadata"]
        print(f"  [{hit['score']}] {meta['level']} · {meta['source']} p.{meta['page']} · {hit['text'][:90]}…")