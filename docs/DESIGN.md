# DESIGN – Kairo

## Brief
1. **Who / one action.** One person (Sergiu), mostly on the iPhone, sometimes at the laptop at night. The one action:
   log something in under 2 seconds (an expense, a journal line, a plan), then glance at "what now".
2. **Feel.** Calm, precise, tactile.
3. **References** (taken from, not copied):
   *Teenage Engineering* (OP-1 / TX-6): numbered sections, tiny mono labels, one orange signal colour, hardware-like toggles.
   *Braun / Dieter Rams*: warm greys, generous restraint, nothing decorative.
   *Things 3*: the joy of checking something off; quiet lists. *Linear*: density without clutter, keyboard first on desktop.
4. **Content.** Real data only (his accounts, entries, plans); empty states say what to do next in one line.
5. **Constraints.** React + Vite + TS PWA served by FastAPI on a Raspberry Pi; installable on iPhone; works offline for
   reading; fonts self-hosted (no CDN); Romanian copy with correct ș ț (comma-below).

## Direction: "desk instrument"
The app is the screen of the Chronos object on the desk. Matte warm-charcoal surface, hairline rules instead of cards,
numbers as the heroes, one green signal that means **now / act**.

### Colour (OKLCH, tinted neutrals – never pure black/white)
| role | dark (default) | light |
|---|---|---|
| `--bg` page | `oklch(0.165 0.006 75)` | `oklch(0.965 0.007 85)` |
| `--bg-2` raised (sheets, inputs) | `oklch(0.205 0.007 75)` | `oklch(0.995 0.003 85)` |
| `--line` hairlines | `oklch(0.29 0.007 75)` | `oklch(0.87 0.008 80)` |
| `--text` | `oklch(0.94 0.008 85)` | `oklch(0.21 0.01 75)` |
| `--muted` | `oklch(0.70 0.01 80)` | `oklch(0.47 0.012 75)` |
| `--faint` | `oklch(0.52 0.01 80)` | `oklch(0.62 0.01 75)` |
| `--signal` accent (now, primary action) | `oklch(0.74 0.18 150)` | `oklch(0.56 0.14 150)` |
| `--good` (only for "done" ticks and positive deltas) | `oklch(0.80 0.10 150)` | `oklch(0.52 0.12 150)` |
| `--bad` (only for "missed" and over-budget) | `oklch(0.70 0.15 25)` | `oklch(0.55 0.17 25)` |

The signal colour is used for exactly: the current-time marker, the active plan, the primary button, the focused
tab. Nothing else uses the signal green (`--good` is the softer, desaturated green for ticks only).

### Type
* **IBM Plex Sans** (400/500/600) – UI and reading. Industrial, has Romanian diacritics, not the default AI face.
* **IBM Plex Mono** (400/500) – every number, time and amount (`font-variant-numeric: tabular-nums`), and the tiny
  uppercase section labels (`01 — BANI`, letter-spacing 0.08em).
* Scale 1.25: 11 · 13 · 15 (base) · 19 · 24 · 30 · 38 · 48. Money hero uses Mono 48/38 at weight 400 – big but light.
* Body line length ≤ 68ch (journal reading column).

### Space & shape
* 4-pt grid: 4 · 8 · 12 · 16 · 24 · 32 · 48. Mobile gutter 16, desktop content column 720 + side rail.
* Hierarchy by type and hairlines, **not cards**. Rows are separated by 1px `--line`.
* Radius by role: 0 for rows and rules, 6 for inputs/buttons, 14 for bottom sheets, 999 for the toggles and the
  quick-add button. No shadows except the sheet (one soft shadow) and the floating add button.

### Motion
* 160 ms ease-out for presses/toggles, 240 ms `cubic-bezier(.2,.8,.2,1)` for sheets. Check-off: the tick draws in 200 ms.
* Nothing animates on load except the now-marker sliding to its place. `prefers-reduced-motion` → no transforms.

### Components
* **Section label**: `01 — AZI` mono 11/uppercase/faint, with a hairline that runs to the right edge.
* **Amount**: mono, sign as a real minus (−), decimals smaller and faint (`1.234`<small>,50</small> lei).
* **Row**: 52px min height (≥44 tap), title left, mono meta right, swipe-free (buttons on long-press menu are avoided:
  explicit small actions instead).
* **Toggle**: hardware-style pill 44×26, knob with an inner ring; on = signal.
* **Stepper**: `−  2  +` mono, for tokens/limits.
* **Bottom bar (mobile)**: 5 items – Azi · Bani · 🎙 · Jurnal · Tu. The centre mic opens the
  conversation (tap = voice, hold = text); it hangs up by itself after a few seconds of silence or on „gata”.
* **Sidebar (≥1024px)**: numbered list Azi · Bani · Jurnal · Tu, Space = talk, `⌘K` = write.

### Signature element
**The day rail**: a horizontal 24-hour ruler under the clock on *Azi* (ticks every hour, labels every 6), with the
green now-marker and small marks for the day's plans.

### Avoid (checked in critique)
Purple gradients, glass, emoji as icons, generic card grids, big shadows, marketing copy, decorative 3D.
