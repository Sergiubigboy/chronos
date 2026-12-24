# V3 handoff

Everything found in a full read of the code on 22 Dec 2026, plus the new UI direction. A fresh context can start
here: tick what is finished, keep the numbers stable. Product decisions stay in `DECISIONS.md`, look in `DESIGN.md`.

## Ground rules

- The owner writes Romanian; app text is Romanian, code and docs are English.
- You talk, Kairo fills in. No forms to start with; every automatic thing can be corrected by hand.
- Pages: Azi, Bani, Jurnal, Tu. Mic in the centre everywhere. Phone first.
- The repo is public: no personal data, keys or `data/`.
- The Pi runs `claude/project-thread-fiyg66` and updates itself from it. Work on another branch; merging there is a deploy
  and needs the owner's yes.
- `/birou` and the desk screens keep their own terminal look (black, white, one green; the round screen has no words).

## Run and check

```
python3 -m venv .venv && .venv/bin/pip install -e '.[dev,desk]' && (cd web && npm ci)
pytest -q && ruff check . && (cd web && npm run build)
make demo          # invented data in /tmp/kairo-demo, then the server
node scripts/ui_check.cjs   # with the demo running on :8431: every screen and sheet, driven in a real browser
```

## Plans
- [x] 1. "Pe mâine" on a daily habit hits the unique index and fails
- [x] 2. A moved habit plan is created again for its original day
- [x] 3. One shared word closes the wrong plan ("am cumpărat lapte" closes "Cumpăr bilete")
- [x] 4. "Gata" with nothing open today can close a plan from a future day
- [x] 5. Spoken times: "mâine la 8 dimineața", "peste o oră", "diseară la 8", "la 7 jumate", "în 20 de minute"
- [x] 6. Settings accept "9:00", which then breaks every plan without an hour; ritual times are not checked at all
- [x] 7. Attaching actions to a habit fails on a foreign key
- [x] 8. Postponing does not move the attached lights/music; the wake-up cannot be cancelled by name; a paused habit stays on today
- [x] 9. A window ("seara") nags by voice every 15 minutes for hours
- [x] 10. The voice step is silent when the voice process is not running
- [x] 11. After "Altă oră", an unrelated short message is swallowed as a wrong time
- [x] 12. Habit suggestions are sent at 03:30
- [x] 13. "Am fost la sală" is not counted in the month's gym days

## Understanding sentences
- [x] 14. "1.500" is read as 1.50
- [x] 15. "am făcut 10 flotări", "trenul la 18", "3 bilete", "2 colete" become money
- [x] 16. "anulează sala de mâine" undoes the last expense
- [x] 17. "45 kg de filament" becomes body weight; "jurnalul de ieri…" becomes an entry; long "jurnal: …" is missed
- [x] 18. "mâine o să plouă" and "nu trebuie să…" become plans

## Brain
- [x] 19. No timeout, a dead client is reused all day, a failed resume is not retried
- [x] 20. Claude does not get the profile and yesterday's summary
- [x] 21. Claude does not see what the quick path, buttons and reminders did since its last turn
- [x] 22. The session changes at midnight instead of 05:00
- [x] 23. Background tasks without a reference can be collected mid-run

## Money
- [x] 24. A lei → euro transfer moves the same number; amounts ≤ 0 pass
- [x] 25. Categories match inside words ("magazin" → gaz, "plata" → pla)
- [x] 26. Euro accounts are missing from totals and charts; the rate is never refreshed
- [x] 27. Buying stock counts as a loss; a period's profit includes all the stock
- [x] 28. Deleting one leg of a transfer or a sale leaves the rest; undo of a sold purchase breaks; deletes have no undo

## Core
- [x] 29. The PIN pad takes 4 digits, the installer makes 6
- [x] 30. No lockout after wrong PINs
- [x] 31. Dead websocket clients leak; Telegram loses messages while disconnected, breaks over 4096 characters, shows raw markdown
- [x] 32. An update restarts only the core, not Telegram/desk/voice
- [x] 33. After a rollback the same broken commit is pulled again every 15 minutes
- [x] 34. Invented weather is shown as real; bus data is never refreshed
- [x] 35. The LED pulse restores the first strip's look on all of them
- [x] 36. Smaller: desk timer after restart, voice idle setting ignored, backup dir ignored in the list, project status stuck

## Web
- [x] 37. Space opens Talk while a button has focus; errors are silent; blank page while loading; stale after resume; raw markdown; journal draft lost on lock
- [x] 38. Missing by hand: edit/delete a transaction, fix a balance, transfer, settle, sell, other hour for a plan, edit/delete an entry, ritual times

## New look
- [x] 39. One sans family with real ș/ț and tabular figures; no mono, uppercase labels or numbered sections (except `/birou`)
- [x] 40. Deep green-blue dark theme and pale mint light theme, auto by daylight; green = signal, amber = now, red = missed
- [x] 41. Azi: the day arc (real sun curve, plans as beads, sun or moon at now), next plan with its actions, no duplicates
- [x] 42. Bani: net worth, readable chart, goal pace, dense project rows, sheets for transactions and accounts
- [x] 43. Jurnal: writer first with a kept draft; Tu: last 14 days for each habit
- [x] 44. Desktop: two columns, conversation as a side panel

## Finish
- [x] 45. Read the firmware (sleep from the phone was undone at once, a noisy slider kept the screens awake, a press in the dark acted); tests, lint, build, a full run in the browser, before/after screenshots, PR

## Everyday round
- [x] 46. Lists, important days, bills and forecast, orders, house rules, calendar, "Kairo a observat", search, recap, iPhone shortcut (decisions 48 to 56)
- [x] 47. Automations offered from what he does by hand, payments from iPhone notifications, nightly notes from conversations, alarm offer before an early start (decisions 57 to 60)

## Next (not started)
- Switching the Pi to this version needs one `sudo systemctl restart kairo-core`; later updates restart every process by themselves.
- The panel needs firmware `desk-2.1` flashed once for its three fixes. The old firmware keeps working.
- The repo is public and `app/agent/prompts/` describes the owner. Make the repo private, or move that text to `data/`.
- Not testable from the cloud: the real microphone and speaker, WLED, Home Assistant, live weather, the bank rate.
