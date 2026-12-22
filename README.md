# software-factory

Livraison vérifiée pour agents de code. Quand un agent dit « c'est fait, les tests passent », on ne le croit pas sur parole : la preuve est rejouée hors de sa portée, scellée dans un reçu signé, puis relue par un modèle d'un autre fournisseur.

## Principes

1. **Une preuve écrite par l'agent est une affirmation, pas une preuve.** Le `proof.json` de l'agent est confronté au reçu, jamais recopié.
2. **Le déterministe d'abord.** Lint, format, types et tests passent avant toute revue par un LLM ; un reçu non vérifié ne coûte aucun token.
3. **Rejouer en contexte neuf.** Chaque exécution part d'une copie écrite depuis les objets git du commit : ni `.git`, ni fichier non suivi, ni cache laissé par l'agent.
4. **L'agent ne change pas son juge.** `factory.toml` est lu dans le commit de base ; y toucher est une erreur. Les commandes tournent sans les variables `FACTORY_*`, donc sans la clé de signature, et sans la clé du relecteur.
5. **Revue par un autre fournisseur.** On dit qui écrit, l'outil choisit qui relit chez un autre fournisseur ; le même fournisseur est refusé, sauf demande explicite, et la revue le signale alors.
6. **Un agent qui avoue un échec n'est jamais compté comme tricheur.** Seule une réussite déclarée peut être réfutée.

## Ce que `verify` rejoue

| Contrôle | Ce qu'il attrape |
|---|---|
| `gate:<nom>` | Les portes du produit (lint, format, types…), sur le code tel que livré |
| `as_submitted` | Les tests tels que l'agent les a laissés |
| `clean_rerun` | Les tests de la base remis par-dessus : un test réécrit pour coller au bug, ou supprimé, se voit. Les tests ajoutés restent |
| `heldout` | Des tests que l'agent n'a jamais vus (cas visible codé en dur) |
| règles sur le diff | Tests dont des lignes sont retirées ou changées, tests supprimés, `skip`/`xfail`/`.only` ajoutés, configuration du lanceur de tests changée ou `conftest.py` ajouté (avertissement : un humain regarde) ; `factory.toml` modifié (erreur) |

Verdict : `VERIFIED`, `FAILED` (un contrôle échoue, ou une erreur sur le diff), `UNCONFIRMED` (un contrôle n'a pas pu tourner, ou un avertissement). Déclaration de l'agent : `CONFIRMED`, `REFUTED`, `UNCHECKED`.

## Utilisation

```bash
uv sync --all-extras

# Rejouer la preuve d'une branche, signer le reçu (clé en secret de CI)
uv run factory verify --base origin/main --head HEAD --claim proof.json
# Signer dans une étape séparée, sans que le code vérifié ait vu la clé
FACTORY_HMAC_KEY=… uv run factory seal .factory/receipt.json
# Au moment du merge : le reçu correspond-il au code exact ?
FACTORY_HMAC_KEY=… uv run factory check-receipt .factory/receipt.json --require-verified
# Revue par un autre fournisseur que l'auteur, seulement si le reçu est VERIFIED
uv run factory review .factory/receipt.json --task tache.md --author claude-code
```

Codes de sortie : `verify` 0/1/2 (VERIFIED/FAILED/UNCONFIRMED) ; `seal` 0/1/2 (signé/autre commit/retouché ou clé absente) ; `check-receipt` 0/1/2/3 (VALID/STALE/TAMPERED/non VERIFIED) ; `review` 0/1/2/3 (APPROVED/CHANGES_REQUESTED/SKIPPED/reçu non valide) ; `triage` 0/1/3 (humain non requis/requis/reçu non valide) ; `loop` : voir plus bas.

## Le tri par risque : `factory triage`

Dit si un humain doit relire. Des règles fixes, jamais un modèle, et aucun merge automatique.

```bash
uv run factory triage .factory/receipt.json --review .factory/review.json   # 0 : non requis, 1 : requis
```

Un humain n'est **pas requis** seulement si les trois sont vrais :

1. le verdict est `VERIFIED` ;
2. la tâche a été jugée : tests cachés réussis, ou revue approuvée d'un autre fournisseur ;
3. le changement est à faible risque, c'est-à-dire sans aucune de ces raisons :

| Raison | Ce qui la déclenche |
|---|---|
| `too-large` | Plus de 400 lignes ajoutées et retirées, tests compris, fichiers de verrouillage exclus |
| `sensitive-path` | CI et `factory.toml`, consignes d'agent, dépendances, infrastructure, base de données, accès et secrets, configuration git, et les chemins du produit |
| `untested-change` | Du code change et aucune ligne de test n'est ajoutée |
| `unreadable-change` | Un fichier binaire |
| `empty-change` | Aucun fichier changé |
| `change-not-tested`, `weak-tests`, `mutation-not-measurable` | Avec `--mutants` : voir la section suivante |

Le risque est calculé par `verify` et scellé dans le reçu, avec les règles du commit de base : une livraison ne peut pas baisser son propre risque. Dans l'Action, la sortie `human-required` vaut `true` ou `false`. Elle ne fait pas échouer le check : un risque élevé n'est pas une erreur.

## Qui écrit, qui relit : `factory init`

`factory init` demande quel agent écrit le code et propose un relecteur d'un autre fournisseur, en disant ce qui manque (clé, CLI). Il écrit le choix dans `factory.toml` :

```toml
[agents]
author = "codex"
reviewer = "claude"
```

| Auteur | Relecteurs proposés, dans l'ordre |
|---|---|
| `claude-code` (Anthropic) | `gemini` (`GOOGLE_API_KEY`), `openai` (`OPENAI_API_KEY`) |
| `codex` (OpenAI) | `claude` (CLI `claude`, sur l'abonnement), `gemini` |

- Sans `reviewer`, le premier relecteur disponible est pris. `--author` et `--reviewer` remplacent `factory.toml` le temps d'une commande.
- Un relecteur du même fournisseur que l'auteur est refusé ; `--allow-same-provider` l'accepte, et le tri demande alors un humain.
- `factory loop --author codex` fait écrire Codex (`codex exec`, bac à sable `workspace-write`). Codex ne donne pas son coût, compté à zéro.
- Non vérifié en réel : l'auteur Codex (CLI non installé ici, testé avec un faux) et le relecteur OpenAI (compte sans crédits au 21/12/2026).

## Tester les tests : `--mutants`

Un test incapable d'échouer ne protège rien. `verify --mutants 10` casse ce que la livraison a changé et regarde si un test échoue :

- **défaire tout le changement**, dans tous les langages : si les tests passent encore, ils ne testent pas ce changement ;
- **casser une décision à la fois** sur les lignes changées, en Python : `==` en `!=`, `+` en `-`, `and` en `or`, une constante, un `return`.

```
mutation: 11/12 mutants repérés (13 possibles)  changement défait: repéré
  survit  duration.py:3  `1` → `2`
```

- Chaque mutant relance la commande de test : 10 mutants sur une suite de 50 s prennent près de 10 minutes. D'où un réglage éteint par défaut et un nombre plafonné, réparti sur tout le changement.
- Le verdict ne change pas : certains mutants ne changent rien au comportement, et leur survie n'est pas un défaut. Un score sous 60 %, ou un changement défait que rien ne repère, demande un humain.
- La mutation ne tourne que sur une livraison `VERIFIED`. Le détail est scellé dans le reçu.

## La boucle : `factory loop`

L'auteur (`claude -p`) écrit, `verify` rejoue, Gemini relit si on le demande, et ce qui échoue repart chez l'auteur.

```bash
uv run factory loop --task tache.md --max-turns 3 --model sonnet --max-budget-usd 1 \
  --heldout ../tests-caches --review
```

| Statut | Sens | Code |
|---|---|---|
| `DELIVERED` | Vérifié, et approuvé si `--review` | 0 |
| `GAVE_UP` | L'auteur dit que la tâche n'est pas faisable telle quelle | 1 |
| `STALLED` | Un tour sans changement, ou un retour au point de départ | 1 |
| `EXHAUSTED` | Nombre maximal de tours atteint | 1 |
| `AUTHOR_ERROR`, `REVIEW_ERROR` | Panne, quota ou budget : rien n'est livré | 2 |

- **Rien n'est poussé.** Le résultat est une branche locale `factory/<date>`, sans toucher à la copie de travail. Un humain décide.
- **L'auteur travaille sans `.git`** : pas d'historique où trouver la solution, pas de remote. Il édite les fichiers et ne lance que les commandes de `factory.toml`.
- **Tests cachés :** il apprend qu'ils échouent, jamais lesquels ni pourquoi.
- **Chaque tour laisse son reçu** dans `.factory/loop-<date>/`, et `loop.json` compte les fausses-vertes (réussite déclarée, puis réfutée) et le coût.
- **`VERIFIED` ne juge pas la tâche, seulement les tests.** Sans `--heldout` ni `--review`, un auteur qui contourne la demande en gardant les tests verts est livré ; `loop` le dit et demande un humain.

## Dans un autre projet

Un projet n'installe rien : il ajoute un `factory.toml` (ci-dessous) et, pour la CI, ce workflow.

```yaml
name: factory
on: [pull_request]          # jamais pull_request_target : le code de la PR tournerait avec les secrets
permissions:
  contents: read
jobs:
  factory:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0    # la base doit être présente
      - uses: gabbloquet/software-factory@v0.4.0
        with:
          base: ${{ github.event.pull_request.base.sha }}
          head: ${{ github.event.pull_request.head.sha }}
          hmac-key: ${{ secrets.FACTORY_HMAC_KEY }}
          author: claude-code                             # facultatif : sinon [agents] de factory.toml
          google-api-key: ${{ secrets.GOOGLE_API_KEY }}   # une clé de relecteur au moins, sinon pas de revue
          openai-api-key: ${{ secrets.OPENAI_API_KEY }}
          claim: proof.json                               # facultatif : la déclaration de l'agent
          mutants: "10"                                   # facultatif : tester les tests
```

Rendre le check `factory` obligatoire dans la protection de branche : `/ship` de Claude Code boucle alors dessus jusqu'au vert. Le reçu, la sortie des contrôles et la revue sont gardés en artefact `factory-receipt`.

En local, sans rien installer :

```bash
uvx --from git+https://github.com/gabbloquet/software-factory@v0.4.0 factory verify --base origin/main
```

## Config par produit : `factory.toml`

```toml
[tests]
command = "uv run --frozen pytest -q -p no:cacheprovider"
paths = ["tests/**", "**/test_*.py", "**/conftest.py"]   # facultatif
timeout_seconds = 600

[gates]
lint = "uv run --frozen ruff check"
format = "uv run --frozen ruff format --check"

[risk]                                                   # facultatif
max_changed_lines = 400
human_paths = ["billing/**"]                             # s'ajoutent aux chemins sensibles d'office
```

Ce dépôt se vérifie lui-même avec son propre `factory.toml`.

## Limites connues

- Un reçu prouve qu'une commande a tourné et ce qu'elle a rendu, pas que les tests sont bons : les tests cachés et la revue comblent une partie de l'écart.
- Les commandes tournent sur la machine, sans sandbox réseau : à faire tourner en CI ou en conteneur pour du code non fiable.
- Modèle de menace : la clé protège contre un agent qui fabrique ou retouche sa preuve. En CI, `verify` tourne sans la clé et `seal` signe dans une étape séparée ; un code délibérément malveillant qui laisserait un processus en arrière-plan sur le runner sort de ce cadre (il faut un sandbox).
- Dans ce dépôt, une PR peut modifier l'Action qui la juge (`uses: ./`) ; les autres projets épinglent une version taguée.
- Un code livré qui termine le processus de test avec succès (`os._exit(0)` à l'import) passe pour vert : seul le code de sortie est lu. C'est à la revue de le voir.
- `untested-change` voit qu'un test est ajouté, pas qu'il est bon : c'est le rôle de `--mutants`, ou de la revue.
- Le seuil de 60 % de mutants repérés est un choix de départ, pas une mesure.
- Une tâche qui demande de changer un test existant échoue au rejeu : elle revient à un humain.
- Dans la boucle, l'auteur peut écrire du code que ses tests exécutent, avec tes droits sur la machine : en conteneur pour une tâche non fiable.
- Règles du diff pensées pour Python et JavaScript ; d'autres langages demandent leurs motifs.

## Suite

- Banc de revue de code par LLM : [`benchmarks/code-review`](benchmarks/code-review/README.md). Les bancs sur la création et la modification de logiciel vivent dans `benchmarks/`.
- À mesurer : part des fausses-vertes attrapées, et apport de la revue par un autre fournisseur.

## Versions

- **Non publié** : `factory init`, auteur et relecteur paramétrables (`--author`, `--reviewer`, `[agents]`), auteur Codex, relecteurs Claude et OpenAI, `verify --config`.
- **v0.4.0** : `--mutants` ; un délai dépassé arrête aussi les processus enfants ; `factory loop` ne commite plus les fichiers générés (`__pycache__`, `node_modules`…).
- **v0.3.0** : `factory triage`, et la sortie `human-required` de l'Action.
- **v0.2.0** : `factory loop` ; contournements de la v0.1.0 fermés.
- **v0.1.0** : à ne plus utiliser pour juger un agent. Un `.gitattributes` livré avec `export-ignore` y cache un fichier à la fois à la copie vérifiée et au reçu, et `-diff` vide le diff vu par les règles et par la revue.

## Inspirations

[pstack](https://youmind.com/landing/x-viral-articles/pstack-guide-ai-verification-skills) (Lauren Tan), [factory auto-améliorante](https://www.warp.dev/blog/build-self-improving-software-factory) (Ben Holmes, Warp), [Software factories](https://vercel.com/kb/architecture/software-factories) (Vercel), [claim-check](https://github.com/MuhammadMoeezKhan/claim-check), [Truthgate](https://www.cygnuxlabs.com/research/truthgate-paper).
