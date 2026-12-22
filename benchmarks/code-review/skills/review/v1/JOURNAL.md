# Skill v1 : journal d'itération

Mis au point le 2026-12-22 sur le split `dev` seulement (10 PR, 3 passages), avec Claude Haiku 5.5, effort `high`. Objectif : réduire le bruit de Haiku sans perdre de détections. Budget : 3 cycles, tous utilisés.

« En trop » : toute trouvaille non créditée (faux positif, doublon ou neutre), sur 27 revues.

| Cycle | Changement | Trouvés | En trop | PR saines approuvées |
|---|---|---|---|---|
| v0 | référence | 48/48 | 25 | 5/6 |
| 1 | méthode de lecture, conditions pour signaler, fusion par cause | 40/48 | 3 | 5/6 |
| 2 | deux règles enfreintes restent deux trouvailles | 48/48 | 15 | 4/6 |
| 3 | une règle, une trouvaille ; une remarque mineure ne bloque pas | 48/48 | 6 | 6/6 |

## À savoir avant de lire ces chiffres

- **Ce sont des chiffres de `dev`** : le skill a été réglé dessus. Seul un run sur le `test` dira s'il généralise.
- **L'auteur n'est pas aveugle.** Opus 5.6 a écrit les PR et a lu les échecs du `test` pendant l'arbitrage. Il n'a utilisé que le `dev` pour écrire v1, ce que rien ne permet de vérifier.
- L'étape 2 (texte qui revient par un outil) et l'étape 3 (faux de test) viennent des défauts D09-1 et D01-3 du `dev`, que d'autres modèles manquaient avec v0.
- Réglé sur Haiku : rien ne dit que v1 aide un modèle déjà peu bruyant.

## Run final sur le `test`

Non concluant : [`results/2026-12-22-skill-v1-test.md`](../../../results/2026-12-22-skill-v1-test.md). v1 ne remplace pas v0 par défaut.
