# Decisions

Assumptions taken while building without asking (BRIEF rule 2). Newest at the bottom.

1. **Repo.** Built in `Sergiubigboy/chronos` (it was empty) instead of a new `kairo` repo.
   ⚠️ The repo is **public** on GitHub: nothing personal goes in git (`data/`, `.env` ignored).
2. **Name.** `Kairo` (default from the brief), set only in `ASSISTANT_NAME` (`.env`).
3. **Claude plan.** Assume Pro: the agent is economical – short system prompt, selective
   memory reads, at most `PROACTIVE_MAX_PER_DAY` proactive LLM calls (rituals use templates
   + a single short LLM call).
4. **Stack.** Python 3.12+, FastAPI, stdlib `sqlite3` (WAL) with numbered SQL migrations
   (no ORM: fewer dependencies on the Pi, SQL is readable). React + Vite + TypeScript PWA.
5. **Scheduler.** Own small asyncio scheduler persisted in SQLite instead of APScheduler:
   commitments and routines already live in DB tables with `next_at`, so a 20 s tick that
   queries due rows survives restarts with no second store. Uses an injectable clock for tests.
6. **Money.** Integer minor units. Old data is RON only (no currency field in
   paznic_project) → migrated as RON. EUR rate stored per transaction (`fx_rate_milli`,
   RON per 1 EUR × 1000); offline default `EUR_RON_FALLBACK=4.97`, refreshed from the
   ECB/BNR feed when the network allows.
7. **Transfers / invest / recover** from the old app (`tag` = transfer/invest/recover/project)
   are migrated 1:1 as transactions, keeping the tag as `kind`, so every account balance is
   identical before/after. Transfers pairs are linked by `transfer_ref`.
8. **Old raw records are preserved.** Every migrated row keeps its original JSON in a
   `legacy_json` column + `legacy_id`, which also makes the migration idempotent
   (`INSERT … ON CONFLICT(legacy_id) DO NOTHING`).
9. **Old "projects.json"** (Bani › Proiecte in paznic) is not in the brief's list; its
   entries are imported as project tags + transactions only when they were not already
   linked to an account transaction (`tx_id`), otherwise only tagged. Raw file copied to archive.
10. **Telegram library:** aiogram 3 (async, fits FastAPI). Separate process, talks to the
    core over HTTP + WebSocket with `CORE_TOKEN`.
11. **Brain fallback.** A deterministic Romanian parser handles the common quick-adds
    (cheltuială/încasare/vânzare/greutate/jurnal/„anulează”) instantly and offline; everything
    else goes to Claude. If Claude is unreachable the parser still works.
12. **Voice.** Default realtime facade is Gemini Live (configurable). The facade gets the
    fast tools + `ask_brain`. Adapters for the real APIs are written but marked
    "untested on hardware/network" in HANDOFF; the simulator drives the same tool path.
13. **Web auth.** PIN → signed session cookie (trusted device, 90 days). Journal has a second
    PIN lock (unlock valid 15 min).
14. **Weather.** Open-Meteo (no key) with Home Assistant as alternative; simulator offline.
