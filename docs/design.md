# The look of Aether

A recovery is used twice a year, by someone whose phone is already broken, often
in the dark, sometimes with one hand. That is the whole brief: the interface has
to be readable at a glance, impossible to mis-tap, and calm enough that the
person does not panic while it wipes their data.

The UI is Skyward's; this is the layer on top — tokens, rules, and the screens
that differ from upstream.

## Colour

Dark is the default, because a recovery is usually opened in a dark room and a
bright screen at 2 a.m. is a hostile thing.

| Token | Value | Used for |
| --- | --- | --- |
| `bg` | `#0B0E14` | the page |
| `surface` | `#141926` | cards, list rows |
| `surface-raised` | `#1C2233` | sheets, the confirm dialog |
| `stroke` | `#2A3247` | 1px separators, card edges |
| `text` | `#E8ECF5` | primary text — 13.9:1 on `bg` |
| `text-dim` | `#9AA6BF` | labels, captions — 7.1:1 on `bg` |
| `aether` | `#7C5CFF` | the accent: selection, progress, the active tab |
| `aether-soft` | `#7C5CFF` at 16% | pressed states, selected rows |
| `danger` | `#FF5D6C` | anything that destroys data |
| `success` | `#34D399` | a finished install, a verified backup |

The accent is violet rather than the usual recovery orange: orange is the colour
of a warning, and most of what this screen does is not a warning. Warnings keep
a colour the accent never takes: `danger` for data loss and for low battery,
including the battery's PNG icons and its XML tints. The base's low-battery
`#ffa244` therefore becomes `#FF5D6C`, not an amber that could read as the
accent's warm cousin.

Every text/background pair above clears WCAG AA at 4.5:1, and `text` clears AAA.

## Type

MiSans VF is already in the image and covers all fifteen locales; KirkMono
carries the terminal. Sizes in dp, at the panel's 420 density (×2.625 to pixels):

| Role | Size / weight | Where |
| --- | --- | --- |
| Title | 26 / 600 | the page's own name |
| Section | 13 / 600, `text-dim`, +0.08em | group headers over lists |
| Body | 17 / 400 | list rows, explanations |
| Value | 17 / 500, tabular | sizes, versions, percentages |
| Caption | 14 / 400, `text-dim` | what a row will do to your data |

Numbers are tabular everywhere, so a progress percentage does not jitter as it
counts.

## Space and shape

A 4dp grid, 20dp page margins, 12dp between rows, 18dp corner radius on cards
and 14dp on buttons. Rows are 64dp tall and buttons 56dp — both larger than the
48dp minimum, because the person tapping may be holding the phone wrong.

Nothing is closer than 12dp to the screen edge except the status bar, and the
panel's rounded corners are respected with a 48dp inset at the top.

## Motion

Motion explains where a thing came from and never decorates:

- page push: 180ms, `cubic-bezier(.2,0,0,1)`, the outgoing page sliding 24dp and
  fading to 60%;
- press: 90ms to `aether-soft`, no scale;
- a running job: a 2dp bar under the header, indeterminate, 1.1s per pass;
- nothing bounces, nothing overshoots, nothing spins for longer than it takes.

## The rules that matter

1. **Destruction is held, not tapped.** Wiping data, formatting, and restoring
   over a live system are all *press and hold for 700ms*, with a ring filling
   around the button. A tap does nothing and says so.
2. **The confirm sheet names what dies.** Not "Are you sure?" but
   "Erases /data, including photos, and the encryption keys. 41.2 GB."
3. **State is always on screen.** Battery, free space, and whether /data is
   decrypted sit in the header of every page. A recovery that hides the
   encryption state is how people lose data they could have kept.
4. **One destructive colour.** `danger` appears on exactly the controls that
   destroy something, and nowhere else — so it still means something.
5. **Every page has a way back** that is not a gesture.

## Screens

Nine pages, in the order the home grid lists them:

| Page | What it is |
| --- | --- |
| Home | four large actions — Install, Backup, Restore, Wipe — and the phone's state |
| Install | a package from storage, sideload, or a second system |
| Backup | what to take, where to put it, how big it will be |
| Restore | the backups found, newest first, with what each holds |
| Wipe | the four kinds, each saying what it takes |
| Files | two panes: the phone's storage and the SD card |
| Terminal | KirkMono, a root shell, no prompt decoration |
| Settings | theme, language, time zone, "flash Aether again" |
| About | model, SoC, battery health, charge cycles, the build |

The home page is the design in one screen: four targets big enough to hit
without looking, and under them a single line of state — `SM-G781B · 62% ·
41.2 GB free · /data encrypted` — which is the answer to the question everyone
actually has when they open a recovery.

## How this lands on the OrangeFox base

The base is OrangeFox R12.0, whose theme engine is TWRP's: XML that names
resources, and assets that are either PNG or SVG tinted at load time. That is a
better fit for this design than it first looks, because almost every colour in
the interface is a `tint` attribute rather than baked into an image — 246 uses
of `#413327` alone, all of them a tint.

| Design token | Where it becomes real |
| --- | --- |
| `aether` `#7C5CFF` | `twres/themes/accent.xml` — nine SVG tints and the `accent` variable; the `styles/` palette files |
| `bg` `#0B0E14` | the page fill, from `styles/Dark.xml`'s `%background%` family |
| `surface` / `surface-raised` | `styles/Dark.xml` card and sheet fills |
| `text` / `text-dim` | `styles/Dark.xml` — replacing the cream theme's `#413327` and `#3c3125` |
| `danger` / `success` | kept from the base's red and green, only lifted for contrast |
| low-battery warning | `#ffa244` in the base's PNGs and tints → `#FF5D6C` |
| MiSans | already in the image; `twres/themes/font.xml` names it |
| hold-to-confirm | the base has no such control; it is the first thing the Rust UI adds |

The `styles/` files are derived from the base's `Dark.xml`, which already points
at the `Default/` asset set — so the dark surfaces exist and only the palette
moves. Every name the customiser can set (`Black`, `Cream`, `Dark`, `Gray`,
`Light`) is written to that one palette, and `themes/style.xml` names `Dark`,
the file it is a copy of. No `styles/Aether.xml` is created: a style name that
resolves to nothing is worse than reusing a name the base already ships.
Nothing is redrawn by hand: `tools/aether_skin.py` applies the colour map and
`tools/aether_theme.py check` refuses a theme whose references do not resolve or
whose text does not clear 4.5:1.
