# Kairo

Personal assistant on a Raspberry Pi: FastAPI + SQLite core (`app/`), React PWA (`web/`), ESP32 desk panel (`firmware/`).
Start with `docs/V3_HANDOFF.md` (work list), then `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/DESIGN.md`.

- App text is Romanian; code, comments and docs are English.
- Everything Kairo can do is a `@tool` in `app/modules/*`; web, Telegram, voice and the brain call the same tools.
- Rules (tokens, limits, plan states) live in code, never in prompts.
- Schema changes are new numbered files in `migrations/sql`. Never edit one that has shipped.
- Time comes from `app.core.clock`; background work from `app.core.tasks.spawn`.
- Check with `pytest -q`, `ruff check .`, `cd web && npm run build`.
- Public repo: never commit `data/`, `.env`, keys or personal details.
- The Pi updates itself from its branch. Merging into that branch is a deploy; ask the owner first.
