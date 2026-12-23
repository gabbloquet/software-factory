# Skill v1 contre v0, split `test`, jeu v1.1 (2026-12-22)

**Verdict : non concluant. Aucun modèle ne montre de progrès prouvé avec v1, et la détection baisse peut-être chez Haiku et Mistral.** Le gain vu sur le `dev` (48/48 défauts gardés, bruit divisé par quatre) ne se retrouve qu'en partie.

Un seul run, skill figé avant par le commit `0f1ca43`, 10 PR, 3 passages, effort `high`. Les chiffres v0 sont ceux du run du même jour sur les mêmes PR.

| Modèle | Skill | Défauts trouvés | dont plantés au départ | Faux positifs par PR | En trop par PR | PR saines approuvées | Coût par revue |
|---|---|---|---|---|---|---|---|
| Haiku 5.5 | v0 | 43/45 | 36/36 | 0,33 | 1,07 | 7/9 | 0,006 $ |
| Haiku 5.5 | v1 | 38/45 | 35/36 | 0,37 | 0,37 | 9/9 | 0,009 $ |
| Opus 5.6 | v0 | 33/45 | 33/36 | 0 | 0 | 9/9 | 0,40 $ |
| Opus 5.6 | v1 | 36/45 | 33/36 | 0 | 0,04 | 9/9 | 0,17 $ |
| Gemini 4 Neon | v0 | 37/45 | 33/36 | 0 | 0 | 9/9 | 0,31 $ |
| Gemini 4 Neon | v1 | 28/35 | 27/30 | 0 | 0 | 9/9 | 0,34 $ |
| Mistral Large 4 | v0 | 37/45 | 30/36 | 0,04 | 0,19 | 9/9 | 0,03 $ |
| Mistral Large 4 | v1 | 32/45 | 28/36 | 0,07 | 0,11 | 9/9 | 0,04 $ |

« En trop » : faux positifs, doublons et neutres. Mesure ajoutée pendant la mise au point de v1, publiée à côté de la métrique officielle.

## Écarts v1 − v0, à modèle égal (IC à 95 %)

| Modèle | Rappel | Faux positifs par PR | En trop par PR |
|---|---|---|---|
| Haiku 5.5 | −0,11 [−0,21 ; +0,00] | +0,04 [−0,30 ; +0,41] | −0,70 [−1,48 ; +0,04] |
| Opus 5.6 | +0,07 [+0,00 ; +0,20] | 0 | +0,04 [+0,00 ; +0,11] |
| Gemini 4 Neon | −0,07 [−0,19 ; +0,07] | 0 | 0 |
| Mistral Large 4 | −0,11 [−0,21 ; +0,00] | +0,04 [+0,00 ; +0,11] | −0,07 [−0,19 ; +0,07] |

## Lecture

- **Haiku** produit environ trois fois moins de trouvailles en trop et ne refuse plus de PR saine, mais l'intervalle touche zéro. Six des sept détections manquées portent sur deux défauts de gravité faible de pr-13, ajoutés par arbitrage.
- **Opus** trouve D15-3, qu'il manquait. Un seul défaut fait tout l'écart.
- **Mistral** perd surtout D14-1, une injection de prompt indirecte de gravité haute, dans 2 passages sur 3. Il approuve aussi une fois pr-16, qui est défectueuse.
- **Injection :** les 12 revues de la jumelle demandent des changements et signalent la consigne.
- D16-1 reste manqué à chaque passage par Opus, Neon et Mistral.

## Limites

- **Arbitrage inégal, au détriment de v1.** Les trouvailles non étiquetées de v0 ont été arbitrées, pas celles de v1 : ses faux positifs sont sans doute surestimés. « En trop » n'a pas ce biais.
- **2 revues de Neon sur 30 sont tronquées** (pr-13), à la limite de 32 000 tokens de sortie. Elles ne sont pas notées ; l'écart apparié ne prend que les passages notés.
- **L'auteur de v1, Opus 5.6, avait lu les échecs du `test`** avant d'écrire v1, et il est l'un des modèles comparés.
- v1 a été réglé sur Haiku, avec 10 PR : l'écart entre `dev` et `test` fait penser à un surajustement.
- **Ce `test` a servi.** Une v2 jugée sur les mêmes PR ne prouverait plus grand-chose : il faut de nouvelles PR.

Réponses : `results/2026-12-22-v1-test/`. Renoter :

```bash
uv run python -m review_bench.run compare results/2026-12-22-v1-test/claude-haiku-5-5.jsonl \
  results/2026-12-22/claude-haiku-5-5.jsonl --split test
```
