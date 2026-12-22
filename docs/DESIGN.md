# DESIGN – Kairo

One person, mostly on the phone, a few seconds at a time. The one action: say or write something, then see "what now".
Tokens live in `web/src/styles/app.css`; this file says what they mean.

## Idea: the day as light

Kairo is about the right moment, so the interface is built on daylight. *Azi* opens with the real sun curve of the day
(sunrise and sunset computed for the configured place). Plans sit on the curve as beads; the sun, or the moon after
sunset, stands at the present minute. The colours come from the same picture: deep sea-green ink at night, pale mint
by day, amber for the sun.

## Colour: four roles

| token | meaning | never used for |
|---|---|---|
| `--go` green | what you can do, and what is done | decoration |
| `--sun` amber | time, and what Kairo noticed by itself (`--warm` surfaces) | buttons that act on data |
| `--bad` red | missed, negative money, delete | warnings that are only information |
| ink (`--bg`, `--ground`, `--raised`, `--line`, `--text`, `--muted`, `--faint`) | everything else | |

* Themes: dark, light, by the sun, or like the phone (Settings). `index.html` sets the theme before the first paint.
* Text keeps at least 4.5:1 on its surface in both themes, `--faint` included.

## Type

* **Instrument Sans Variable**, self-hosted, real ș and ț. Tabular figures everywhere, so columns of money line up.
* No mono, uppercase labels or numbered sections in the app. IBM Plex Mono exists only for `/birou`.
* Decimals and currency are smaller than the number. Real minus sign (−).
* Sizes: 12 only for chart ticks and tab labels, 14 secondary, 16 base, 17 to 19 titles in rows, 28 and up for the page title and totals.

## Space and shape

* Gutter 20. One column, at most 640 px. From 900 px a side bar; from 1240 px the conversation docks on the right.
* A surface (`--raised`, radius 18 to 22) means "one thing to deal with": the next plan, a question from Kairo, the goal.
  Lists are plain rows with hairlines. No shadows except on sheets and toasts.
* Touch targets are at least 44 px. The mic is the only round, green, raised thing on the screen.

## Behaviour

* Everything Kairo filled in can be opened and corrected: movements, balances, plans, habits, journal entries.
* Data changes answer with a toast. If it can be reversed, the toast has *Anulează*.
* The last known data is shown at once and refreshed behind; offline, a bar says so and reading still works.
* Drafts (journal, message) survive a reload and a locked journal.
* Errors are sentences that say what to do. Nothing fails silently.
* Motion: 140 ms on presses, about 240 ms on sheets, nothing on load. `prefers-reduced-motion` turns it off.
* Copy: plain Romanian, sentence case, the words he uses ("amânări", not "jetoane").

## The desk

* `/birou` (HDMI): terminal look, black, white, one green, mono frame, no big clock. The app pages shown inside it take
  neutral tokens from `.tm-page` in `desk.css` and lose their buttons, because nothing can be pressed there. The journal is not shown.
* Round screen: shapes only, no words. 2.4" screen: landscape, soft-key labels above the real buttons.
