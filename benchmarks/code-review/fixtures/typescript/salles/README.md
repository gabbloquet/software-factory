# Salles

Room booking for the associations of a neighbourhood, with an assistant that reads requests written in free text. See [ARCHITECTURE.md](ARCHITECTURE.md).

```bash
npm ci
npm test            # vitest
npm run typecheck   # tsc --noEmit
```

Running the server needs `MISTRAL_API_KEY`, `MAIL_API_URL`, `MAIL_API_KEY` and `MAIL_FROM` in the environment; `PORT`, `DATABASE_PATH` and `CALENDAR_ALLOWED_HOSTS` are optional. Then `npm start` (Node 26 or later).
