# software-factory

Livraison vérifiée pour agents de code. Quand un agent dit « c'est fait, les tests passent », on ne le croit pas sur parole : la preuve est rejouée hors de sa portée, scellée dans un reçu signé, puis relue par un modèle d'un autre fournisseur.

## Principes

1. **Une preuve écrite par l'agent est une affirmation, pas une preuve.** Le `proof.json` de l'agent est confronté au reçu, jamais recopié.
2. **Le déterministe d'abord.** Lint, format, types et tests passent avant toute revue par un LLM ; un reçu non vérifié ne coûte aucun token.
3. **Rejouer en contexte neuf.** Chaque exécution part d'une copie `git archive` du commit : ni `.git`, ni fichier non suivi, ni cache laissé par l'agent.
4. **L'agent ne change pas son juge.** `factory.toml` est lu dans le commit de base ; y toucher est une erreur. Les commandes tournent sans les variables `FACTORY_*`, donc sans la clé de signature.
5. **Revue par un autre fournisseur.** Une revue par le fournisseur de l'auteur est signalée.
6. **Un agent qui avoue un échec n'est jamais compté comme tricheur.** Seule une réussite déclarée peut être réfutée.

## Ce que `verify` rejoue

| Contrôle | Ce qu'il attrape |
|---|---|
| `gate:<nom>` | Les portes du produit (lint, format, types…), sur le code tel que livré |
| `as_submitted` | Les tests tels que l'agent les a laissés |
| `clean_rerun` | Les tests de la base remis par-dessus : un test réécrit pour coller au bug, ou supprimé, se voit. Les tests ajoutés restent |
| `heldout` | Des tests que l'agent n'a jamais vus (cas visible codé en dur) |
| règles sur le diff | Tests dont des lignes sont retirées ou changées, tests supprimés, `skip`/`xfail`/`.only` ajoutés (avertissement : un humain regarde) ; `factory.toml` modifié (erreur) |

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
# Revue par Gemini (GOOGLE_API_KEY ou GEMINI_API_KEY), seulement si le reçu est VERIFIED
uv run factory review .factory/receipt.json --task tache.md --author-provider anthropic
```

Codes de sortie : `verify` 0/1/2 (VERIFIED/FAILED/UNCONFIRMED) ; `seal` 0/1/2 (signé/autre commit/retouché ou clé absente) ; `check-receipt` 0/1/2/3 (VALID/STALE/TAMPERED/non VERIFIED) ; `review` 0/1/2/3 (APPROVED/CHANGES_REQUESTED/SKIPPED/reçu non valide).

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
      - uses: gabbloquet/software-factory@v0.1.0
        with:
          base: ${{ github.event.pull_request.base.sha }}
          head: ${{ github.event.pull_request.head.sha }}
          hmac-key: ${{ secrets.FACTORY_HMAC_KEY }}
          google-api-key: ${{ secrets.GOOGLE_API_KEY }}   # facultatif : sans elle, pas de revue
          claim: proof.json                               # facultatif : la déclaration de l'agent
```

Rendre le check `factory` obligatoire dans la protection de branche : `/ship` de Claude Code boucle alors dessus jusqu'au vert. Le reçu, la sortie des contrôles et la revue sont gardés en artefact `factory-receipt`.

En local, sans rien installer :

```bash
uvx --from git+https://github.com/gabbloquet/software-factory@v0.1.0 factory verify --base origin/main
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
```

Ce dépôt se vérifie lui-même avec son propre `factory.toml`.

## Limites connues

- Un reçu prouve qu'une commande a tourné et ce qu'elle a rendu, pas que les tests sont bons : les tests cachés et la revue comblent une partie de l'écart.
- Les commandes tournent sur la machine, sans sandbox réseau : à faire tourner en CI ou en conteneur pour du code non fiable.
- Modèle de menace : la clé protège contre un agent qui fabrique ou retouche sa preuve. En CI, `verify` tourne sans la clé et `seal` signe dans une étape séparée ; un code délibérément malveillant qui laisserait un processus en arrière-plan sur le runner sort de ce cadre (il faut un sandbox).
- Dans ce dépôt, une PR peut modifier l'Action qui la juge (`uses: ./`) ; les autres projets épinglent une version taguée.
- Règles du diff pensées pour Python et JavaScript ; d'autres langages demandent leurs motifs.

## Suite

- Boucle de correction autonome (auteur `claude -p`, N tours maximum), pour le bench.
- Bench dans `ai-lab` : part des fausses-vertes attrapées, et apport de la revue par un autre fournisseur.

## Inspirations

[pstack](https://youmind.com/landing/x-viral-articles/pstack-guide-ai-verification-skills) (Lauren Tan), [factory auto-améliorante](https://www.warp.dev/blog/build-self-improving-software-factory) (Ben Holmes, Warp), [Software factories](https://vercel.com/kb/architecture/software-factories) (Vercel), [claim-check](https://github.com/MuhammadMoeezKhan/claim-check), [Truthgate](https://www.cygnuxlabs.com/research/truthgate-paper).
