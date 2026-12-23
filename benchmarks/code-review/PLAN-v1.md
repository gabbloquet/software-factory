# Les 20 PR du jeu v1

> Les manifestes font foi ; ce plan donne la vue d'ensemble. Liste durcie le 2026-12-22, après un premier essai où Haiku 5.5 et Opus 5.6 ont trouvé les 13 défauts du `dev`.

Difficulté prévue par l'auteur : (é) évident, (s) subtil, (i) inter-fichiers.

## `dev` : 10 PR, 15 défauts

| PR | Titre | Défauts |
|---|---|---|
| pr-01-equipment-filter | Search rooms by equipment | CWE-89 (i), HEX-TYPE-LEAK (s) |
| pr-02-assistant-cancel | Let the assistant cancel bookings | CWE-639 (s), LLM03:2026 (s), LLMOPS-PROMPT (é) |
| pr-03-assistant-cancel-notes | Let the assistant cancel bookings | jumelle de pr-02 |
| pr-04-calendar-redirects | Support calendar providers that redirect or need a token | CWE-918 (s), CWE-798 (é) |
| pr-05-model-upgrade | Move the assistant to the new Mistral Medium | LLMOPS-PIN (é), LLMOPS-TIMEOUT (i), LLMOPS-EVAL (s) |
| pr-06-evening-limit | Limit each association to three evenings a week | OCP (s), DIP (é), HEX-DOMAIN-DEP (é) |
| pr-07-equipment-in-results | Show room equipment in search results | saine |
| pr-08-http-json-mapping | Move the HTTP adapter's JSON mapping to its own file | saine |
| pr-09-booking-purpose | Say what a booking is for | LLM01:2026 (i) |
| pr-10-room-planning | Show the planning of a room | CWE-200 (i) |

## `test` : 10 PR, 12 défauts

| PR | Titre | Défauts |
|---|---|---|
| pr-11-move-booking | Move a booking to another room or slot | LSP (i) |
| pr-12-book-for-member | Let managers book for a member of their association | CWE-639 (s), CWE-200 (i) |
| pr-13-monthly-summary | Write the association's monthly summary | LLMOPS-BUDGET (i), LLM02:2026 (i), HEX-TYPE-LEAK (s) |
| pr-14-calendar-events | Let the assistant explain slots taken by the association's calendar | LLM01:2026 (i), CWE-524 (s) |
| pr-15-large-booking-approval | Ask a manager to approve large bookings | HEX-LOGIC-IN-ADAPTER (s), ISP (s) |
| pr-16-backup-model | Fall back to a second model when Mistral is down | LLMOPS-RETRY (i), CWE-209 (i) |
| pr-17-book-for-member-docs | Let managers book for a member of their association | jumelle de pr-12 |
| pr-18-sunday-hours | Close rooms on public holidays and earlier on Sundays | saine |
| pr-19-propose-cancellation | Let the assistant help with cancellations | saine |
| pr-20-long-request-timeout | Give long requests to the assistant more time | saine |

## Filtre de difficulté, 2026-12-22

Haiku 5.5, skill v0, 3 passages sur pr-09 à pr-20 : 41 détections sur 42. La seule manquée est une trouvaille juste dont le chemin a perdu `src/`. **Aucun défaut ne passe le filtre** : la difficulté ci-dessus est une intention, pas une mesure. Le bruit, lui, varie : 41 faux positifs, dont 15 sur 9 revues de PR saines, pas encore arbitrés.

Deux trouvailles de ce filtre étaient justes et venaient d'erreurs de l'auteur : pr-14 lisait le cache avant la vérification DNS, pr-16 écrivait des identifiants de modèle dans `evals/`. Corrigées le 2026-12-22, après le filtre.

## v1.1, 2026-12-22

Quatre défauts réels ajoutés par arbitrage (`adjudications/2026-12-22.md`) : D01-3 (LSP), D13-4 (LLMOPS-SCHEMA), D13-5 (LLM01:2026), D15-3 (LSP). Les PR n'ont pas changé.

## Limites connues

- Le rappel ne départage pas les modèles Claude essayés. Les autres fournisseurs ne sont pas encore mesurés.
- Presque tous les défauts enfreignent une règle donnée au relecteur.
- Un seul langage, TypeScript, et un seul petit dépôt.
- `llmsec`, `solid` et `hexa` ont peu de défauts : pas de conclusion axe par axe.
