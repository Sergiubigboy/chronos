# Progress

Updated: 2026-12-22. Tests: `pytest -q`, `ruff check .`, `cd web && npm run build`, `node scripts/ui_check.cjs` (browser).

| # | Stage | Status | Notes |
|---|---|---|---|
| 0 | Foundation | ✅ | FastAPI core, SQLite (WAL, numbered migrations), settings, injectable clock, event bus, tool registry |
| 1 | Money + journal + migration | ✅ | Integer money, accounts/transfers/stock/sales/debts/projects, net-worth goal; journal with FTS, photos, "on this day", Obsidian export. Migration verified on Sergiu's real sample `chronos_data.zip` (balances match, idempotent) and synthetic fixtures; the full data lives on the Pi |
| 2 | Brain + Telegram | ✅ (offline-tested) | Claude Agent SDK with in-process MCP tools, Romanian quick parser first, Telegram bot (owner-only). Real Claude and real Telegram not exercised here (no tokens in this environment) |
| 3 | Commitments + negotiation | ✅ | State machine, postpone tokens, emergency switches, vacation, escalation ladder, proofs, `/confirm/{token}`, adaptive tone, patterns, rituals, optional referee report. All knobs editable in Settings |
| 4 | Web PWA | ✅ | Azi, Bani, Jurnal (PIN), Angajamente, Rutine (drag timeline), Casă, Corp, Chat, Setări; mobile-first, dark + light; screenshots reviewed on 390px and 1440px |
| 5 | Home + routines + transit | ✅ (simulated) | WLED, Home Assistant, music (Music Assistant → Google Assistant SDK fallback), weather (Open-Meteo), GTFS buses with "leave by". Real devices only via `.env` |
| 6 | Meals + health | ✅ | Folded into the conversation (decision 15); meal photos estimated by the brain; weight/measurements/gym |
| 7 | Voice | ✅ (simulator) | Wake word (openWakeWord), Gemini Live facade with fast tools + `ask_brain`, fallback STT → brain → TTS, mic muted while speaking, daily cost limits. Gemini Live verified with a real session (tool call + audio); not yet on real mic/speaker |
| 9 | Project hub | ✅ (fake runner) | New projects built by Claude Code on the Pi, one git repo each, Telegram reports, resume/undo |
| 10 | v2 redesign | ✅ | Plans/habits/moments replace commitments+routines (migration 002), habits learned from what he does, projects-centric money, pages Azi/Bani/Jurnal/Tu, talk button with auto hang-up. Branch `claude/project-thread-x457qk` |
| 11 | v3 | ✅ | Full bug pass (45 items in `docs/V3_HANDOFF.md`), new interface (`docs/DESIGN.md`), desk firmware 2.1 |
| 8 | Dev mode + delivery | ✅ | Worktree branch → Claude Code → tests → approval → merge → restart → health check → rollback (tested with fake ops). systemd units, `deploy/install_pi.sh`, `.env.example`, HANDOFF |

## Open

- Voice on the Pi: speaker, mic, wake word.
- See "Next" in `docs/V3_HANDOFF.md`.
- Train an openWakeWord model for „Kairo” (until then: „hey jarvis”).
- OpenAI Realtime adapter (setting exists, falls back to the pipeline today).
- Static demo of the UI: `scripts/build_demo.sh` → `web/dist-demo/`.
