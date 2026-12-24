# Architecture

Kairo (working name; one constant `ASSISTANT_NAME` in config) is a single assistant with
one brain, one memory and one list of plans, reachable through several "mouths":
Telegram, the web PWA and voice on the Raspberry Pi.

```
 voice (Pi)   Telegram bot   Web PWA
     │             │            │
     └──── HTTP / WebSocket ────┘
                   │
        ┌──────────▼──────────┐
        │  core (FastAPI)     │   app/core
        │  ─ REST + WS events │
        │  ─ tool registry    │   app/core/tools.py   ← one list of actions
        │  ─ scheduler        │   app/scheduler       ← plans, rituals, house actions
        │  ─ notifier         │   app/core/notify.py  ← proactive messages, escalation
        └──────────┬──────────┘
                   │
        ┌──────────▼──────────┐
        │  brain              │   app/agent
        │  Claude Agent SDK,  │   persistent ClaudeSDKClient, tools exposed as an
        │  in-process MCP     │   in-process MCP server built from the registry
        │  + offline parser   │   deterministic fast path / fallback (no network)
        └──────────┬──────────┘
                   │
   modules: finance, journal, plans (+ actions),  meals, health, home,
            transit, memory, dev, printer, lists, dates,
            bills, studio, rules, autopilot, phone, agenda, noticed,
            recall                                      app/modules
   integrations: wled, home_assistant, music, gtfs, weather, telegram, voice
                 (each with a simulator), bambu                         app/integrations
                   │
        SQLite (WAL) data/kairo.db  +  Obsidian vault  Assistant/*.md
```

## Key rules

* **One tool registry** (`app/core/tools.py`). Every module registers its actions as tools
  (name, Romanian description, JSON schema, handler). The same registry feeds:
  the Claude agent (MCP server), the web (`POST /api/tools/{name}`) and the voice
  facade (fast tools subset). "Every UI action is a tool and vice versa."
* **Money is integer minor units** (bani / cents). `amount_minor` + `currency` + the
  RON/EUR rate saved on the transaction date. No floats in storage.
* **Plans state machine lives in code** (`app/modules/plans.py`), not in the
  prompt. Postpone tokens, escalation ladder, vacation mode and the emergency "fail
  switch" are enforced by the code; the LLM can only call the transitions that the code
  allows.
* **Hardware is optional.** Each integration has a `Sim*` implementation selected when the
  matching `.env` variable is empty. Tests and cloud runs use simulators.
* **Secrets only in `.env`.** `data/` and `.env` are git-ignored. Dev mode runs in a git
  worktree with no access to `data/` or `.env`.
* **Prompts are files** in `app/agent/prompts/*.md` (Romanian, warm and direct tone).

## Processes (systemd on the Pi)

| unit | command | role |
|---|---|---|
| `kairo-core` | `python -m app.main` | API, web, scheduler, brain |
| `kairo-telegram` | `python -m app.integrations.telegram_bot` | bot, talks to core over HTTP + WS |
| `kairo-voice` | `python -m app.integrations.voice` | wake word, realtime facade, `ask_brain` |

If voice or Telegram fall over, the core keeps running. The core restarts by itself and is
the health-check target for dev-mode rollback.

## Data

* `data/kairo.db` – SQLite in WAL mode, versioned migrations in `migrations/sql/NNN_*.sql`.
* `data/photos/` – journal and meal photos.
* `data/vault/Assistant/` (or `VAULT_PATH`) – long-term memory in Markdown, journal day
  exports in `Assistant/Jurnal/YYYY-MM-DD.md`.
* `data/archive/` – untouched secondary data from chronos_data, with README.
* `data/backups/` – daily DB + photo backups (rotated).

## Proactivity

The scheduler ticks every 20 s. It:

1. materializes habits into today's plans, activates plans whose time arrived and walks the escalation ladder
   (Telegram → voice on the desk → LED pulse → repeat → missed + discussed in the evening);
2. runs rituals (morning briefing, evening planning + journal question, weekly report,
   weekly/monthly money report);
3. runs house actions attached to plans (wake, evening) at their lead time.

Model (v2, 17 Dec): **moments** (things done, from speech/journal) → **habits** (series, said or learned
nightly from moments) → **plans** (one day's item: a promise or a habit occurrence, optional house actions).

Outgoing messages go through `notify.py`, which writes them into the `messages` table
(same conversation for every channel) and pushes them on the WebSocket event bus; the
Telegram process forwards them to Sergiu with inline buttons.
