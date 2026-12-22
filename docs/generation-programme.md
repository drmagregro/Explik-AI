# Génération du programme de révision (tâche 26)

Programme d'entraînement par chapitre jusqu'à l'échéance : **fiche → flashcards → QCM → examen blanc**, avec priorité aux notions fragiles. L'agent Suivi l'appelle avec l'outil `generer_programme` et explique le résultat.

## Principe

Le calcul est **en Python, pas par le LLM** : à profil et résultats identiques, le programme est identique, donc testable. Le modèle ne fait qu'expliquer ce que l'outil renvoie.

## Fichiers

| Fichier | Rôle |
|---|---|
| `coach/planning.py` | Calcul du programme (`generer_programme`) |
| `tools/planning.py` | Outil `generer_programme`, sans argument |
| `tools/__init__.py` | Enregistre l'outil dans `lister_outils_coach` |
| `agents/suivi.py` | `choisir_outils(..., "generer_programme")` et description mise à jour |
| `prompts/suivi.md` | Section « Générer le programme de révision » (remplace « Limites actuelles ») |
| `storage/database.py` | `remplacer_programme` et `lister_programme` (séances prévues) |
| `tests/test_planning.py` | 12 tests, sans réseau |

Le profil (échéance, minutes par jour) est déjà injecté par `prompts/profil.md` ; l'outil le relit en base.

## Algorithme

1. **Données** : échéance et minutes par jour du profil. Erreur claire (`ErreurService`) s'ils manquent ou si l'échéance est passée.
2. **Priorité des chapitres** : `poids = difficulté × (1 + part de notions fragiles)`. Une notion est fragile sous 60 % de réussite (`SEUIL_FRAGILE`), avec au moins une réponse. Ordre décroissant du poids, puis ordre du cours.
3. **Séances** : par chapitre, fiche, flashcards, quiz (de 25 min pour un chapitre facile à 45 min pour un chapitre difficile). Puis, **dernier tour avant l'échéance**, un examen blanc par chapitre (50 min).
4. **Placement** : jour après jour, de aujourd'hui jusqu'à la veille de l'échéance. Une séance qui ne tient plus dans la journée passe au lendemain, et sa durée est plafonnée au temps disponible : **jamais plus que les minutes par jour**.
5. **Si le temps manque** : on essaie des formules de plus en plus légères et on garde la première qui tient avant l'échéance.

   | Formule | Séances par chapitre |
   |---|---|
   | 1 | fiche, flashcards, quiz, examen |
   | 2 | fiche, flashcards, quiz |
   | 3 | fiche, quiz |
   | 4 | quiz |

   Si même la formule 4 ne tient pas, le programme est partiel : `complet` vaut `false` et `non_couverts` liste les chapitres laissés de côté. L'agent doit le dire à l'élève.
6. **Enregistrement** : les séances sont écrites dans la table `seances` (`statut = 'prevue'`, `date_prevue`, `duree_minutes` prévue). **Aucun changement de schéma.**

## Données en base

`remplacer_programme` supprime uniquement les séances `prevue` **avec** une `date_prevue`, puis insère le nouveau programme. Les séances faites et les quiz en cours (sans date prévue) ne sont jamais touchés. Régénérer le programme est donc sans risque.

## Résultat de l'outil

L'outil renvoie un résumé court (la sortie des outils est coupée à 4000 caractères) : `echeance`, `jours_disponibles`, `minutes_par_jour`, `formule`, `complet`, `nb_seances`, `minutes_total`, `non_couverts`, et pour chaque chapitre ses `notions_fragiles` et ses 7 premières séances. Le détail complet est en base (`lister_programme`).

## Validation (critères de la tâche)

- [x] Le programme couvre tous les chapitres avant l'échéance : `test_couvre_tous_les_chapitres_avant_l_echeance`, et `complet` / `non_couverts` quand c'est impossible
- [x] Il ne dépasse jamais le temps disponible par jour : `test_ne_depasse_jamais_le_temps_par_jour`

## Limites et suite

- Cette version s'appuie sur le taux de réussite par notion existant (`taux_reussite_par_notion`). Quand le suivi par compétences sera mergé, ses données pourront entrer dans le calcul du poids dans `_ordonner`.
- Pas de gestion des jours de repos ni de créneaux horaires : une séance est placée à une date, pas à une heure.
- Un seul programme à la fois : un nouveau remplace l'ancien.

## Tester

```bash
python -m unittest tests.test_planning -v
```
