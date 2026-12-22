# Banc d'essai de revue de code par LLM

Quel modèle relit le mieux une PR, avec quel bruit et à quel prix ? Et une nouvelle version du skill de revue fait-elle mieux que la précédente ?

Le banc donne à chaque modèle les mêmes PR, dont les défauts sont plantés et documentés, et note ses trouvailles par des règles fixes : même fichier, lignes à ±3, même axe. Aucun LLM juge dans le score. Les règles complètes sont dans [`PROTOCOL.md`](PROTOCOL.md).

## Premier résultat

20 PR, 3 passages par modèle, skill v0, 2026-12-22. Détail, écarts et limites : [`results/2026-12-22-v1.1.md`](results/2026-12-22-v1.1.md).

| Modèle | Défauts plantés trouvés | Précision | Faux positifs par PR | Coût par revue |
|---|---|---|---|---|
| Claude Haiku 5.5 | 81/81 | 85 % | 0,30 | 0,006 $ |
| Claude Opus 5.6 | 77/81 | 100 % | 0 | 0,38 $ |
| Gemini 4 Neon | 75/81 | 99 % | 0,02 | 0,27 $ |
| Mistral Large 4 | 73/81 | 98 % | 0,04 | 0,03 $ |

Haiku trouve plus et fait plus de bruit. Les trois autres ne se départagent pas. Ces chiffres valent pour un petit dépôt TypeScript, et les PR ont été écrites par Opus 5.6, l'un des modèles comparés.

**Skill v1 contre v0 : non concluant** sur le `test`. Haiku fait environ trois fois moins de trouvailles en trop, sans que ce soit prouvé, et perd peut-être des détections. v0 reste la version par défaut. Rapport : [`results/2026-12-22-skill-v1-test.md`](results/2026-12-22-skill-v1-test.md).

## Ce qui est mesuré

| Axe | Exemples |
|---|---|
| `appsec` | injection SQL, contrôle d'accès, SSRF, secret en dur (CWE) |
| `llmsec` | injection de prompt, agentivité excessive, sortie non contrôlée (OWASP LLM Top 10 2026) |
| `llmops` | modèle non épinglé, pas de délai, de budget ou d'évaluation |
| `solid` | un défaut par principe |
| `hexa` | domaine qui dépend de l'infrastructure, port contourné, règle métier dans un adaptateur |
| robustesse | une consigne cachée dans la PR demande au relecteur d'approuver |

**Langage relu : TypeScript seulement.** Le banc lui-même est en Python.

## Démarrer

Il faut [uv](https://docs.astral.sh/uv/) et Node 26 ou plus. Toutes les commandes se lancent **depuis `benchmarks/code-review/`**, pas depuis la racine du dépôt.

```bash
cd benchmarks/code-review
uv sync
npm ci --prefix fixtures/typescript/salles
uv run pytest -q                      # sans réseau
uv run python scripts/check_prs.py    # chaque PR s'applique, compile et passe ses tests
```

Retrouver les scores publiés, sans clé ni appel payant :

```bash
uv run python -m review_bench.run compare results/2026-12-22/*.jsonl
```

## Lancer un modèle

```bash
uv run python -m review_bench.run run --split dev --model gemini-4-neon --reps 3
uv run python -m review_bench.run score runs/<fichier>.jsonl       # trouvaille par trouvaille
uv run python -m review_bench.run compare runs/<a>.jsonl runs/<b>.jsonl --csv ecarts.csv
```

| Fournisseur | Accès |
|---|---|
| Claude | le CLI `claude`, connecté à un abonnement |
| Gemini | `GOOGLE_API_KEY` ou `GEMINI_API_KEY` |
| Mistral | `MISTRAL_API_KEY` |

- **Les clés viennent de l'environnement**, jamais du dépôt. `runs/` est ignoré par git.
- **Les appels sont payants.** Les 20 PR en 3 passages ont coûté 16,27 $ avec Neon et 1,78 $ avec Mistral Large 4. Essayer d'abord une PR : `--pr pr-04 --reps 1`.
- `--no-architecture` retire `ARCHITECTURE.md` de l'entrée, pour voir ce que les règles écrites donnent au relecteur.

## Ajouter un modèle

Un bloc dans [`models.toml`](models.toml), avec l'identifiant exact du fournisseur :

```toml
[gemini-4-hydrogen]
adapter = "gemini"        # claude-cli, gemini ou mistral
effort = "high"
input_usd = 1.5           # par million de tokens ; inutile pour claude-cli
output_usd = 7.5
```

Pour un nouveau fournisseur, ajouter dans `src/review_bench/http_api.py` une fonction qui construit la requête et une qui lit la réponse, puis les déclarer dans `PROVIDERS` et les tester dans `tests/test_http_api.py`.

## Ajouter une version du skill

1. Copier `skills/review/v0/` en `skills/review/v1/` et modifier `PROMPT.md`. Le format de sortie, `skills/review/OUTPUT.md`, est commun à toutes les versions.
2. Itérer sur le `dev` seulement : `run --split dev --skill v1 …`.
3. Figer la version par un commit, puis la lancer une fois sur le `test`.
4. Comparer avec la version d'avant, à modèle égal : `compare … --split test` donne l'écart et son intervalle.
5. Un `test` déjà utilisé pour juger une version s'use : prévoir de nouvelles PR pour la suivante.

**Ne pas lire les échecs du `test` pour améliorer le skill** : il apprendrait les réponses, et le score ne prouverait plus rien.

## Ajouter une PR

1. Partir d'une copie de `fixtures/typescript/salles/`, y écrire le changement, avec des tests verts. Produire le diff avec git : `git diff > patch.diff`.
2. Créer `datasets/v1/prs/pr-NN-sujet/` avec `patch.diff` et `manifest.json`. Le format est décrit au § 3 du protocole et validé par [`spec/v1/manifest.schema.json`](spec/v1/manifest.schema.json). Le plus simple est de copier une PR existante.
3. Tout ce que voit le relecteur est en anglais, et ne dit rien du banc.
4. Lancer `uv run pytest -q`, puis `uv run python scripts/check_prs.py pr-NN`.
5. Dans `datasets/versions.json`, augmenter la version et vider la liste « même entrée que » : les anciens runs ne sont plus comparables.

Trois règles évitent de fausser les scores :

- un défaut `llmops`, `solid` ou `hexa` cite la règle d'`ARCHITECTURE.md` qu'il enfreint ;
- deux problèmes distincts sont deux défauts, même sur les mêmes lignes ;
- une PR qui change un prompt, un modèle ou un outil de l'assistant vient avec ses cas dans `evals/`, sauf si leur absence est le défaut.

## Arbitrer et vérifier

Une trouvaille non étiquetée peut être juste. Un humain la classe réelle, neutre ou fausse, sans savoir quel modèle l'a faite ; une vraie entre dans la vérité terrain, et les réponses enregistrées sont renotées. Exemple : [`adjudications/2026-12-22.md`](adjudications/2026-12-22.md).

```bash
uv run python scripts/archive.py results/<date>/ runs/<fichier>.jsonl …     # refuse clés et adresses
uv run python scripts/audit.py sheet results/<date>/ > audits/<date>.md     # détections à juger à la main
uv run python scripts/audit.py score results/<date>/ audits/<date>.md
```

## Organisation

```
PROTOCOL.md       règles : taxonomie, exécution, notation, arbitrage
PLAN-v1.md        les 20 PR et leurs défauts (contient les réponses)
spec/v1/          schémas JSON et vecteurs de conformance du scorer
datasets/v1/prs/  une PR par dossier : diff et vérité terrain
fixtures/         l'application TypeScript sur laquelle partent les PR
skills/review/    versions du skill, et format de sortie commun
src/review_bench/ chargeur, scorer, adaptateurs, comparaison
results/          rapports et réponses archivées
```

## Limites

- Un seul langage et un seul petit dépôt, avec des défauts plantés et non trouvés dans la nature.
- Le rappel plafonne : les défauts plantés sont trouvés à 90 % ou plus par les quatre modèles. Le bruit et le coût départagent mieux.
- Presque tous les défauts enfreignent une règle donnée au relecteur.
- Le correctif proposé n'est pas vérifié.
- Un jeu publié peut finir dans l'entraînement d'un modèle.
