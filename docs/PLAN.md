# Plan

Order = priority from BRIEF.md. Each stage ends with something that runs, tested and committed.

| # | Stage | Done when |
|---|---|---|
| 0 | Foundation: docs, backend + web skeleton, config, tests, simulators | `make dev` starts locally, tests pass |
| 1 | Data: DB schema, Finance + Journal API, migration from chronos_data with report | money totals and journal counts match the source (tested on fixtures) |
| 2 | Brain + Telegram: Agent SDK with finance/journal tools, Telegram bot, vault memory | "am dat 45 de lei pe filament" creates the right transaction |
| 3 | Commitments: model, state machine, scheduler, escalation, evening/morning rituals, weekly report, `/confirm/{token}` | an ignored commitment messages Sergiu and negotiates a new time |
| 4 | Web PWA: Today, Money, Journal, Commitments, Chat, login | screenshots pass design critique on mobile and desktop |
| 5 | Home + routines: WLED, Home Assistant, music (Music Assistant + old fallback), buses | "fă-mi trezirea la 7" creates the routine; simulation ramps LEDs and starts music |
| 6 | Meals + health: meal photos with estimate, daily target, weight | a Telegram photo shows in the day's total |
| 7 | Voice: wake word, realtime facade, `ask_brain`, echo guard, cost cap | works end-to-end in the simulator with the same tools |
| 8 | Dev mode + delivery: branch, tests, approval, rollback; Pi install; backup; HANDOFF.md | Sergiu can install on the Pi following only HANDOFF.md |

Status of each stage is tracked in `PROGRESS.md` at the repo root.
