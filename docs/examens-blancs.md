# Examens blancs chronométrés (tâche 53)

Un examen blanc mélange plusieurs chapitres, dure un temps fixé, se corrige en une fois à la fin et s'enregistre avec un score par notion.

## Deux façons de le passer

- **Page « Examen blanc »** (`pages/5_examen_blanc.py`) : choix des chapitres, du nombre de questions et de la durée, puis compte à rebours à l'écran, toutes les questions d'un coup et bouton « Rendre ma copie ». Quand le temps est écoulé, la copie est rendue automatiquement.
- **Agent Quiz** (`creer_examen`, `rendre_examen`) : l'élève demande un examen dans le chat, reçoit le sujet complet, répond en une fois (« 1B 2A 3D… ») et reçoit la correction.

Les deux utilisent le même code, dans `coach/quiz.py`.

## Fichiers

| Fichier | Rôle |
|---|---|
| `coach/quiz.py` | `Examen`, `creer_examen`, `temps_restant`, `rendre_examen` ; la génération des questions est extraite dans `_generer_questions`, partagée avec `creer` |
| `agents/quiz.py` | Outils `creer_examen` et `rendre_examen`, description de l'agent mise à jour |
| `prompts/quiz.md` | Section « Examen blanc » |
| `pages/5_examen_blanc.py` | Interface avec compte à rebours |
| `tests/test_quiz.py` | Classe `TestExamen`, 9 tests, sans réseau |

## Fonctionnement

- **Questions** : réparties entre les chapitres choisis, un appel au modèle par chapitre, avec le même prompt, le même niveau d'élève et les mêmes notions fragiles que le QCM. 10 questions au maximum (`EXAMEN_MAX_QUESTIONS`), au moins une par chapitre.
- **Durée** : choisie, sinon 1 min 30 par question. Le chrono démarre à la création de l'examen (`horloge`, remplaçable dans les tests). `temps_restant()` donne les secondes restantes.
- **Correction** : faite par le code, pas par le modèle. Une réponse vide ou illisible compte fausse. Un examen sans le bon nombre de réponses est refusé sans rien enregistrer.
- **Temps dépassé** : signalé (`temps_depasse`), mais la copie est corrigée quand même.
- **Enregistrement** : une séance `examen` en base avec score, score max et durée, et chaque réponse avec sa notion. Cela alimente `notions_a_revoir` et les notions fragiles des prochains quiz. Aucun changement de schéma.
- **Bilan** : note sur 20, score, durée, score par notion, notions à revoir, correction complète.
- **Examen remplacé avant la fin** : sa séance est marquée manquée.
- **Quiz** : un examen n'entre pas dans la comparaison « progression par rapport au quiz précédent ».
- **Agent** : le sujet est renvoyé en texte et non en JSON, et la correction des questions justes se limite à leur numéro, pour tenir dans la limite de 4000 caractères d'un résultat d'outil (testé avec 10 questions toutes fausses).

## Validation (critère de la tâche)

- [x] Un examen blanc chronométré est passé, noté et enregistré : `test_chrono_et_note_enregistree`, et la page testée de bout en bout avec `streamlit.testing`

## Limites et suite

- Seulement des QCM. La question argumentée corrigée par grille (tâches 53 / 64) et l'inspiration des sujets officiels par RAG (tâches 65 / 68) ne sont pas encore dans `dev` : elles viendront s'ajouter à `creer_examen` et `rendre_examen`.
- L'examen en cours vit en mémoire : si l'application redémarre, il est perdu.
- Pas de remise en cours d'un examen : un rechargement de la page garde l'examen tant que la session Streamlit reste ouverte.

## Tester

```bash
python -m unittest tests.test_quiz -v
```
