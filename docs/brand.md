# Lastro brand

Everything below lives in `src/lastro/brand/` and ships inside the package, so every page works offline.

## The idea

Ballast is the weight at the bottom of a boat that keeps it upright, and the gold that backs a currency.
The mark is a plain **L whose foot is an ingot**: thin at the top, all the weight at the bottom.
What an agent leans on should look like that: settled, heavy, hard to tip over.

## Logo

| File (`brand/logo/`) | Use |
|---|---|
| `lastro-logo.svg`, `lastro-logo-dark.svg` | the logotype: the symbol is the L of **Lastro**, read as one word. Use it everywhere the name fits |
| `lastro-symbol.svg`, `lastro-symbol-dark.svg` | symbol alone, only where the name does not fit (from 16 px up) |
| `*-mono.svg` | one colour, follows `currentColor` |
| `favicon.svg` | paper tile, reads on light and dark tabs |

- The logotype is the symbol followed by `astro`, never the symbol next to the full name.
  The symbol is as tall as the `t`, sits on the same baseline, and the `a` tucks into the bevel
  of the ingot at the font's own letter spacing. `astro` is drawn as outlines, so it never depends on a font.
- Smallest logotype: 20 px tall. Below that, the symbol alone.
- Clear space around the logo: the width of the stem on every side.
- Do not recolour the foot with an alert colour, add a shadow or glow, or put the logo inside a box.

## Type

| Token | Family | For |
|---|---|---|
| `--lt-font-ui` | Atkinson Hyperlegible Next | everything on screen: titles, buttons, lists |
| `--lt-font-read` | Literata | the body of a note in the reader |
| `--lt-font-mono` | Atkinson Hyperlegible Mono | file paths, line numbers, code |

All three are SIL Open Font License 1.1, from [google/fonts](https://github.com/google/fonts), cut to Latin
with every Portuguese accent by `tools/brand_fonts.py`. Licences sit next to the files in `brand/fonts/`.

| Token | Size | Weight | For |
|---|---|---|---|
| `--lt-fs-6` | 33 | 700 | one big number, or the one line of an empty screen |
| `--lt-fs-5` | 26 | 700 | screen title (one per screen) |
| `--lt-fs-4` | 21 | 700 | panel title |
| `--lt-fs-3` | 17 | 600 | card title; reading text in Literata at 400 |
| `--lt-fs-2` | 15 | 400 / 600 | buttons, lists, option text |
| `--lt-fs-1` | 13 | 400 | counts, dates, paths, labels |

Two weights per card at most (400 and 600 or 700). Sentence case everywhere. No uppercase eyebrows.

## Colour

- Ink on paper in the light theme, the same ink at night in the dark theme. Surfaces step up in
  lightness (`--lt-bg` < `--lt-surface` < `-2` < `-3`); the higher one is the one in front.
- **One brand colour**, ink blue `--lt-accent`: the main action, the selection, a link. Text on it is `--lt-accent-text`.
- **Red and amber are alerts only**: `--lt-danger` = blocking, `--lt-warn` = important. Always with their icon.
- `--lt-fam-1` to `--lt-fam-8` colour the subjects on the map, in that order, never cycled. A ninth subject goes grey.
  They avoid red and amber on purpose. Checked for colour blindness (adjacent pairs) and 3:1 on the surface.
- Every text pair meets WCAG AA (4.5:1) in both themes; `tests/test_brand.py` checks it.

## Icons

`brand/icons.svg` holds one `<symbol id="i-...">` per icon: Lucide (ISC) plus four drawn for Lastro
(`i-lastro`, `i-conflict`, `i-option-a`, `i-option-b`). Use: `<svg class="icon"><use href="icons.svg#i-law"/></svg>`.
24 grid, 2 px stroke, `currentColor`.

**An icon replaces the word** whenever the icon says the same thing:

| Becomes an icon | Icons |
|---|---|
| what a note is | `i-law` `i-decision` `i-state` `i-memory` `i-file` `i-agent` |
| what is wrong | `i-conflict` `i-superseded` `i-duplicate` |
| how urgent | `i-blocking` (red) `i-important` (amber) |
| where to go | `i-decisions` `i-reader` `i-map` `i-open-reader` `i-show-map` `i-back` |
| what to do | `i-edit` `i-save` `i-search` `i-filter` `i-ok` `i-option-a` `i-option-b` `i-theme-light` `i-theme-dark` |

The word stays in the legend, in the tooltip and in `aria-label`, never next to the icon on every card.
What stays text: the words of the note itself, the two options of a decision, names and numbers.

## Text on screen

The page is read like it is for an 11-year-old: short words, one idea per sentence, a verb on every button.

- **A card shows at most 20 words**: a title of up to 8 words, then at most one line of up to 12.
  The rest is one click away (open in the reader).
- One title per screen, then cards, then small grey details. Nothing else competes.
- **A label is only for a value that means nothing alone** (a date, a count). It is `--lt-fs-1`, `--lt-muted`,
  sentence case, with no background, no border and no hover, so it never looks like a button.
- A button is a verb (`Keep this one`) or an icon from the list above with a tooltip.
- No box around text that is already grouped by space. No card inside a card.

## Motion

Motion is always on: `--lt-dur` (220 ms) with `--lt-ease`, on `transform` and `opacity`.
Do not use `prefers-reduced-motion` to switch it off; keep movement short and calm instead.
