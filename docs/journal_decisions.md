# Journal des décisions

Ce journal garde la trace des choix du projet : ce qu'on a décidé, ce qu'on a écarté, pourquoi, et ce que ça a donné. Il sert à justifier nos choix à l'oral.

**Règle : chacun ajoute ses entrées dans sa Pull Request, au moins une par sprint.** Les entrées les plus récentes sont en bas.

## Modèle d'entrée

```
### AAAA-MM-JJ · Titre court
- **Auteur** :
- **Décision** :
- **Alternatives envisagées** :
- **Raison** :
- **Résultat** :
```

> Les premières entrées ont été reconstituées à partir du code, du README et de l'historique Git. Chaque auteur relit les siennes et corrige ou complète les champs marqués « à compléter ».

---

### 2026-11-12 · Mémoire de la conversation : fenêtre glissante
- **Auteur** : Ethan
- **Décision** : n'envoyer au modèle que les 10 derniers échanges (`MAX_ECHANGES_HISTORIQUE = 10`). L'interface garde l'historique complet.
- **Alternatives envisagées** : résumer les anciens échanges avec un second appel au modèle ; envoyer tout l'historique.
- **Raison** : chaque token est facturé et compte dans le palier gratuit de Groq. Une fenêtre glissante est prévisible et sans appel supplémentaire, alors qu'un résumé risque de perdre ou de déformer des détails. 10 échanges suffisent pour une séance de révision.
- **Résultat** : fonctionne. Limite connue : au-delà de 10 échanges, un prénom donné au tout début peut être oublié.

### 2026-11-12 · Modèle de vision : `qwen/qwen3.8-27b` sur Groq
- **Auteur** : Anjara
- **Décision** : utiliser un modèle dédié à la vision (`VISION_MODEL`) pour lire les photos de cours et les schémas, séparé du modèle de texte. Pillow sert à préparer l'image avant l'envoi.
- **Alternatives envisagées** : à compléter.
- **Raison** : le modèle de texte (`openai/gpt-oss-120b`) ne lit pas les images. Qwen est disponible sur Groq, le provider déjà utilisé.
- **Résultat** : l'élève peut joindre une photo dans le chat et importer un cours en photo. À compléter : qualité de lecture constatée, cas d'échec.

### 2026-11-13 · Boucle agentique plafonnée, erreurs d'outils renvoyées au modèle
- **Auteur** : Fara
- **Décision** : la boucle agentique s'arrête après `MAX_TOURS_AGENT = 5` appels d'outils. Le résultat d'un outil est coupé à 4000 caractères. Une erreur d'outil n'est pas levée : elle est renvoyée au modèle comme résultat.
- **Alternatives envisagées** : boucle sans limite de tours ; faire échouer toute la réponse à la première erreur.
- **Raison** : un plafond évite les boucles infinies et protège le quota. Renvoyer l'erreur au modèle lui permet de corriger sa demande au tour suivant. Couper les résultats évite de saturer le contexte.
- **Résultat** : fonctionne. À compléter : un cas où le plafond de 5 a bloqué une demande.

### 2026-11-14 · Orchestrateur : chaque agent est un outil
- **Auteur** : Matteo
- **Décision** : pour l'orchestrateur, chaque agent est un outil `demander_agent_<nom>`. Chaque agent a son propre prompt (`prompts/*.md`) et seulement les outils dont il a besoin.
- **Alternatives envisagées** : un seul agent avec tous les outils ; un routage par mots-clés dans le code.
- **Raison** : un agent avec peu d'outils choisit mieux, et ajouter un agent (Analyse, bientôt) ne demande qu'un outil de plus. C'est le modèle qui comprend la demande, pas une liste de règles.
- **Résultat** : l'orchestrateur délègue à Lecture, Quiz et Suivi, et l'interface affiche quel agent a travaillé (tâche 42).

### 2026-11-15 · Validation humaine des actions sensibles
- **Auteur** : Matteo
- **Décision** : un outil irréversible est marqué `sensible=True`. La boucle ne l'exécute jamais d'elle-même : elle se met en pause, l'interface affiche un résumé, et l'outil ne tourne qu'après le clic sur « Confirmer ».
- **Alternatives envisagées** : demander une confirmation par écrit dans le chat ; ne rien confirmer.
- **Raison** : une confirmation écrite dépend du modèle, qui peut l'oublier ou l'inventer. Les boutons sont sous le contrôle du code. L'agent Lecture, qui lit du contenu venu de l'extérieur, n'a aucun outil sensible.
- **Résultat** : `supprimer_objectif` et `exporter_anki` passent par Confirmer / Annuler.

### 2026-11-30 · Quiz : le modèle propose, le code corrige
- **Auteur** : Fara
- **Décision** : les questions d'un quiz sont générées en JSON validé, puis les QCM sont corrigés par le code (comparaison de la lettre choisie), jamais par le modèle.
- **Alternatives envisagées** : laisser le modèle corriger et noter.
- **Raison** : une note ne doit jamais être inventée. Le code est déterministe et testable.
- **Résultat** : fonctionne. Un bug a été trouvé et corrigé : la lettre choisie n'était pas lue quand l'élève répondait par une phrase (« je pense que c'est B »). Tests ajoutés pour ce cas et pour les réponses ambiguës.

### 2026-12-02 · Photo de cours : ContextVar et texte traité comme une donnée
- **Auteur** : Anjara
- **Décision** : le modèle de l'orchestrateur ne lit pas les images. L'interface envoie le texte avec la mention `[Photo jointe]` et dépose la photo dans `PHOTO_JOINTE` (une `ContextVar`, séparée par session). L'agent Lecture la récupère avec `importer_cours` et `analyser_photo`.
- **Alternatives envisagées** : envoyer l'image directement à l'orchestrateur ; stocker la photo dans une variable globale.
- **Raison** : seul le modèle de vision lit les images. Une `ContextVar` évite que deux élèves se voient mélanger leurs photos. Le texte lu sur une photo est une donnée, jamais une instruction (protection contre l'injection de prompt, tâche 43).
- **Résultat** : l'import d'un cours en photo fonctionne depuis le chat et la page Documents.

### 2026-12-02 · Sortie vocale : edge-tts
- **Auteur** : Fara
- **Décision** : lire les réponses à voix haute avec edge-tts, voix française.
- **Alternatives envisagées** : à compléter.
- **Raison** : gratuit, sans clé API, voix française correcte.
- **Résultat** : l'interrupteur « Réponse vocale » fonctionne. Contrepartie : le texte lu part chez Microsoft, à signaler dans l'avertissement RGPD (tâche 44).

### 2026-12-02 · Export Anki : genanki, identifiants stables, outil sensible
- **Auteur** : Ethan
- **Décision** : fabriquer un paquet `.apkg` avec `genanki`, un deck `Matière::Chapitre` par chapitre. Les identifiants du modèle de carte et du deck sont fixes, et chaque carte a un `guid` calculé à partir de sa question. L'outil `exporter_anki` est sensible et réservé à l'agent Suivi. La page Documents propose aussi un bouton de téléchargement direct.
- **Alternatives envisagées** : export CSV (import manuel, pas de design) ; identifiants aléatoires à chaque export.
- **Raison** : avec des identifiants stables, un ré-export met à jour les cartes dans Anki au lieu de les dupliquer. Le `.apkg` s'importe d'un double-clic.
- **Résultat** : import réussi dans Anki. La première version, sans style, a été jugée trop basique : un CSS a été ajouté (carte arrondie, étiquettes Question / Réponse, mode sombre).


## RAG : ingestion et index (tâche 63)

- **Découpage** : morceaux de 300 à 500 mots, coupés de préférence sur les titres (Thème, Notions, Capacités, Exercice), 50 mots de chevauchement sinon.
- **Métadonnées** : niveau, type, source, page, thème (+ titre, lien et année pour citer la source).
- **Embeddings** : `intfloat/multilingual-e5-small` en local sur CPU (Groq ne fait pas d'embeddings), préfixes `passage:` / `query:`.
- **Index** : ChromaDB persistant dans `data/index/` (hors Git), reconstruit de zéro par `python -m scripts.indexer`.
- **Cycle 4** : on n'indexe que les pages SVT du document (champ `pages` du catalogue), car il contient toutes les matières.
- **Mesures** (Mac de …, date …) : … morceaux, construit en … s.
- **Contrôle** : « méiose brassage » → … (niveau et document des 3 premiers résultats).