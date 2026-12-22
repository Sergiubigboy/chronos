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
```

## Plans
- [ ] 1. "Pe mâine" on a daily habit hits the unique index and fails
- [ ] 2. A moved habit plan is created again for its original day
- [ ] 3. One shared word closes the wrong plan ("am cumpărat lapte" closes "Cumpăr bilete")
- [ ] 4. "Gata" with nothing open today can close a plan from a future day
- [ ] 5. Spoken times: "mâine la 8 dimineața", "peste o oră", "diseară la 8", "la 7 jumate", "în 20 de minute"
- [ ] 6. Settings accept "9:00", which then breaks every plan without an hour; ritual times are not checked at all
- [ ] 7. Attaching actions to a habit fails on a foreign key
- [ ] 8. Postponing does not move the attached lights/music; the wake-up cannot be cancelled by name; a paused habit stays on today
- [ ] 9. A window ("seara") nags by voice every 15 minutes for hours
- [ ] 10. The voice step is silent when the voice process is not running
- [ ] 11. After "Altă oră", an unrelated short message is swallowed as a wrong time
- [ ] 12. Habit suggestions are sent at 03:30
- [ ] 13. "Am fost la sală" is not counted in the month's gym days

## Understanding sentences
- [ ] 14. "1.500" is read as 1.50
- [ ] 15. "am făcut 10 flotări", "trenul la 18", "3 bilete", "2 colete" become money
- [ ] 16. "anulează sala de mâine" undoes the last expense
- [ ] 17. "45 kg de filament" becomes body weight; "jurnalul de ieri…" becomes an entry; long "jurnal: …" is missed
- [ ] 18. "mâine o să plouă" and "nu trebuie să…" become plans

## Brain
- [ ] 19. No timeout, a dead client is reused all day, a failed resume is not retried
- [ ] 20. Claude does not get the profile and yesterday's summary
- [ ] 21. Claude does not see what the quick path, buttons and reminders did since its last turn
- [ ] 22. The session changes at midnight instead of 05:00
- [ ] 23. Background tasks without a reference can be collected mid-run

## Money
- [ ] 24. A lei → euro transfer moves the same number; amounts ≤ 0 pass
- [ ] 25. Categories match inside words ("magazin" → gaz, "plata" → pla)
- [ ] 26. Euro accounts are missing from totals and charts; the rate is never refreshed
- [ ] 27. Buying stock counts as a loss; a period's profit includes all the stock
- [ ] 28. Deleting one leg of a transfer or a sale leaves the rest; undo of a sold purchase breaks; deletes have no undo

## Core
- [ ] 29. The PIN pad takes 4 digits, the installer makes 6
- [ ] 30. No lockout after wrong PINs
- [ ] 31. Dead websocket clients leak; Telegram loses messages while disconnected, breaks over 4096 characters, shows raw markdown
- [ ] 32. An update restarts only the core, not Telegram/desk/voice
- [ ] 33. After a rollback the same broken commit is pulled again every 15 minutes
- [ ] 34. Invented weather is shown as real; bus data is never refreshed
- [ ] 35. The LED pulse restores the first strip's look on all of them
- [ ] 36. Smaller: desk timer after restart, voice idle setting ignored, backup dir ignored in the list, project status stuck

## Web
- [ ] 37. Space opens Talk while a button has focus; errors are silent; blank page while loading; stale after resume; raw markdown; journal draft lost on lock
- [ ] 38. Missing by hand: edit/delete a transaction, fix a balance, transfer, settle, sell, other hour for a plan, edit/delete an entry, ritual times

## New look
- [ ] 39. One sans family with real ș/ț and tabular figures; no mono, uppercase labels or numbered sections (except `/birou`)
- [ ] 40. Deep green-blue dark theme and pale mint light theme, auto by daylight; green = signal, amber = now, red = missed
- [ ] 41. Azi: the day arc (real sun curve, plans as beads, sun or moon at now), next plan with its actions, no duplicates
- [ ] 42. Bani: net worth, readable chart, goal pace, dense project rows, sheets for transactions and accounts
- [ ] 43. Jurnal: writer first with a kept draft; Tu: last 14 days for each habit
- [ ] 44. Desktop: two columns, conversation as a side panel

## Finish
- [ ] 45. Read the firmware; tests, lint, build, a full run in the browser, before/after screenshots, PR
