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
15. **Meals and everything else go through the one conversation** (Sergiu, 16 Dec). No separate
    meal/health pages that need attention: meals are commitments of kind `window` (optional,
    off by default), logged by chat or photo; the Body page only shows what the chat recorded.
16. **Every negotiation knob is a runtime pref** (Sergiu, 16 Dec): tokens/day, emergency
    switches/month, escalation ladder minutes, which ladder steps are on (voice, LEDs), tone,
    meal strictness, referee report (off by default), ritual times, cost limits. Stored in
    `kv.prefs`, editable from Settings or by chat (`system_set_pref`). `.env` only gives the
    starting values.
17. **Goal metric** for "30.000 € by 2027" = net worth in EUR (accounts + stock at cost +
    receivables − debts), not just cash.
18. **Cost limits live in prefs.** The voice process reports its spend to the core
    (`system_usage_add`); over the TTS limit it stays silent and only logs, over the realtime
    limit it falls back to STT → brain → TTS.
19. **Wake word.** Until a custom „Kairo” openWakeWord model is trained, the voice process uses
    the pretrained „hey jarvis” model.
20. **Demo clock.** `KAIRO_FAKE_NOW` shifts the clock for demos/screenshots only; never set it on the Pi.
21. **Project hub** (Sergiu, 17 Dec): Kairo is also his hub for new projects. `project_new` creates a git repo
    under `PROJECTS_DIR` (outside Kairo's repo) and runs Claude Code headless there with only the
    subscription token; deny rules keep it out of Kairo's folder. Each run is a commit (undoable),
    sessions are resumed for follow-ups, results arrive on Telegram. Off by default.
22. **Old `.env` names** (`TELEGRAM_CHAT_ID`, `WLED_IP_MAIN/FLOOR`, full HA service URL) are accepted so the
    old file can be pasted. Several WLED strips are driven together.
23. **Gemini Live model** default `gemini-live-1` (Google's stable Live model; 2.5 native audio is a preview
    with shutdown 31 Mar 2027). Verified 17 Dec with real sessions. `gemini-4-live`, `gemini-3.8-live` also work.
24. **Voice = Gemini talks, Claude thinks** (Sergiu, 17 Dec). The voice model gets the day's context at session
    start and does small talk and fast tools itself. `ask_brain` is declared NON_BLOCKING: Claude runs in the
    background while the voice says "stai să mă uit" and keeps talking; the answer comes back with
    scheduling WHEN_IDLE so it never cuts Sergiu off. The prompt forbids stating numbers before the answer
    arrives (in tests, the 2.5 model invented a sum; gemini-live-1 waited correctly).
25. **Voice in the browser** (`/voce`) for laptop and phone: the browser does echo cancellation, so barge-in
    works on speakers; the core relays audio and keeps the API key. Python 3.10+ supported for laptops.
26. **v2: you talk, Kairo fills in** (Sergiu, 17 Dec). Angajamente, Rutine, Casă and Corp pages are gone.
    One model: moments (done) → habits (series) → plans (a day's item). Pages: Azi, Bani, Jurnal, Tu.
27. **Promises are strict, habits are soft.** What he says he will do escalates; what Kairo learned asks once and
    then lets go. A learned habit becomes strict only if he says so. A plan may have no hour (reminders at
    `flex_checkpoints`, missed at `day_end`).
28. **Habits are learned in code, nightly**: same first word stem on ≥`learn_min_days` days in 21 days; weekdays that
    appear in at least half the weeks and cover ≥75% of the days; hour = median if the spread is ≤90 min.
    Sundays the brain also reads the journal (`habits.md`). Forgotten habits are never re-learned.
29. **Money is projects-centric.** No standalone stock: stock belongs to a business project; Personal is a project;
    unassigned items go to „Diverse”. Migration 002 moves old data.
30. **Voice hangs up by itself** after `voice_idle_end_s` of silence or when the voice model calls
    `end_conversation` („gata”, „mersi, atât”). `/voce` redirects to the main site with the talk sheet open.
31. **LEDs: Kairo is the WLED expert** (Sergiu, 17 Dec). Effects and palettes are read from the strip itself and picked
    by name; a bare colour means a solid colour (drops the running effect and palette, which is why "pune roșu" seemed
    to do nothing); every segment is changed, not only the first; effects default to slow; strobe/blink-type effects
    are never chosen unless asked by name. Curated moods in `home_lights_mood`; `home_lights_raw` for anything else.
32. **Music picks a backend that exists**: `/api/services` tells whether Music Assistant (with the speaker entity) or the
    Google Assistant SDK is installed; errors say what is wrong in plain words. `system_diagnose` / `python -m app.diag`
    checks LEDs, HA, music, Gemini, Claude.
33. **Kairo changes its own code by itself** (Sergiu, 17 Dec: "să-și construiască singur", "să pună automat pe GitHub").
    `dev_request` → Claude Code (installed CLI or the one bundled in claude-agent-sdk) in a worktree → tests → applied
    automatically (`dev_auto_apply`), site rebuilt, restart only if Python changed, `git push origin HEAD`
    (`dev_auto_push`). `python -m app.run` restarts Kairo (exit 75) and rolls back a change that crashes the start.
    `dev_undo` reverts with a new commit (no force push). The brain also has WebSearch/WebFetch.
34. **Self-update** (Sergiu, 18 Dec: no terminal): under `app.run`, every `update_check_min` minutes Kairo fetches its
    branch, fast-forwards (or merges its own unpushed dev commits), reinstalls if `pyproject.toml` changed, rebuilds
    the site, restarts, and rolls back if the start fails. It never updates over files edited by hand. Dev changes run
    one at a time; a change whose tests fail is retried on top of newer code (`dev_retry`).
35. **v3: the day as light** (22 Dec, Sergiu asked for the new model's own view of everything). New look in `DESIGN.md`;
    the numbered sections, mono labels and the day rail are gone. Pages and the "you talk, Kairo fills in" model stay.
36. **Everything filled in by Kairo is correctable by hand**, from the row itself: movements, balances, transfers, stock, debts,
    plans, habits, journal entries. Reversible actions offer *Anulează* in the toast instead of asking first.
37. **A promise can be reopened the same day** (`plans_reopen`), except after an emergency exit. Moving a plan that is more
    than an hour away is free; later than that it costs a postponement.
38. **Spoken turns are messages.** What was said by voice is kept in the same conversation, and an answer that arrives after
    you hung up is sent to you instead of being lost.
39. **The conversation sits beside the page** on wide screens, and over it on the phone.
40. **The journal is not shown on `/birou`**: the big screen faces the room and there is nothing there to type a PIN with.
41. **Only his own promises are strict.** What other people schedule (school, doctor, rehearsals) is a reminder: it moves freely.
    `plans_postpone(changed_by_others=true)` turns a strict plan into one. Only strict plans spend postponements.
42. **Food is off until he turns it on** (`food_tracking`): not in the context, the messages or the site.
43. **Who he is lives in memory, not in the prompt.** The prompt is in a public repo; facts come from `data/` and he can
    correct them by talking. `finance_archive_project` puts away a project that isn't his.
44. **Changing its own code is a setting** (`dev_enabled`). Its commits carry only an id, never his words, because the repo may be public.
45. **The printer is only read, over the local network.** Kairo listens to the Bambu MQTT reports (port 8883) and never sends
    a command except "send me the full state". Reading does not need Developer Mode, so the printer stays on its cloud and app.
46. **The access code is typed in Settings, not in `.env` or the chat.** It is tried first and kept in the local database only if
    the printer answers. It is sent only to private addresses; the printer's certificate is self-signed, so it is not verified.
47. **One message per event**: done, paused, failed. A print he cancels himself is not reported. The last state is saved, so a
    print that ends during a restart is still announced. `printer_status` answers everything else.

## Everyday round (24 December 2026)
48. **"Kairo noticed" is found by code, not by the model** (`noticed.py`). At most three lines on Azi, each with the button that
    settles it, and the same lines in the morning briefing. It never sends messages of its own; hidden lines come back later if still true.
49. **A bill is closed by saying it was paid.** "Am dat 40 pe Netflix" matches the open bill; undoing the money reopens it. A bill
    marked automatic is noted by itself on its day, with an undo button. Subscriptions are suggested only after three regular months.
50. **The forecast is arithmetic and says so**: what he has, plus known bills, minus an ordinary day times the days left.
51. **An order becomes a sale when it is delivered**, never earlier. Taking the sale back reopens the order.
52. *(Withdrawn by 57: work hours.)*
53. **House rules are data run by code.** One event, a time window, the same steps as plans. Sleep mode and pause silence them, and
    the presence sensor has a ten minute cooldown. Events missed by more than 20 minutes wait for the next day.
54. **The calendar is read only**, through its private iCal link, kept in the local database and never logged or returned by the API.
    Only public https hosts are fetched, redirects included.
55. **The iPhone shortcut has its own key** (`/api/say`). The key can only talk to Kairo, is sent in a header, and one tap replaces it.
    An answer slower than 40 seconds arrives as a message.
56. **Voice gets only the quick new tools directly**; analysis (recap, search, prices, reports) goes through `ask_brain`, so the
    realtime model keeps a short list.

## Less to note, more by itself (24 December 2026)
57. **Nothing that needs him to keep records.** Filament stock, work hours and print prices were removed the day they shipped: the
    Bambu app has them, and he will not type them twice. A new feature must fill itself in from talk, sensors, the printer, the
    calendar or the phone. Their tables from migration 005 stay, unused.
58. **Kairo offers automations, he does not start them** (`autopilot.py`). A gesture made by hand on five days out of fourteen at about
    the same hour, or on four days within ten minutes of arriving, becomes an offer with one button. Yes makes an ordinary house rule. No is
    kept for a year. Rules and wake-ups never count as gestures.
59. **Payments come from the phone's own notifications** (`phone.py`, `/api/phone`), forwarded by an iPhone automation with the shortcut key.
    Code reads them: a sum, a currency and a payment word are required; codes, refusals and offers are dropped and no text is stored. The
    same sum within ten minutes is one payment, and what he says about it later goes on the same movement.
60. **At night the brain reads yesterday's talk and writes down what nobody noted**, only through adding tools and only what he said
    clearly. What it wrote is shown the next morning on Azi.
