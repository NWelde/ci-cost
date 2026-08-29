# 04 — Design system

## Goal

A token set and type system specific to this product, defined before any component is built.
No component in task 05 may introduce a colour, size, or font not defined here.

## The design problem

Subject: a CI bill. Audience: an engineer who owns one and suspects it is too high. The page's
single job is to turn a repo name into a defensible per-vendor monthly figure **without letting
the reader mistake an extrapolation for a measurement**.

That last clause is the whole problem. A 1.3-day sample stretched to a month carries a ×23
multiplier. Every other pricing calculator prints the dollar and hides the multiplier. This one
does not, and the design exists to make that visible rather than footnoted.

## Palette

Define as CSS custom properties on `:root`.

| Token | Hex | Role |
|---|---|---|
| `--paper` | `#EDEFEA` | page background, cool bone |
| `--paper-raised` | `#F7F8F4` | vendor rows, input field |
| `--ink` | `#14181C` | headlines, figures |
| `--ink-muted` | `#5B6169` | labels, secondary prose |
| `--rule` | `#CBD1C9` | dividers, row borders |
| `--measured` | `#2D5D62` | the measured share, deep teal |
| `--excluded` | `#8C3B2E` | minutes a vendor cannot run, rust |
| `--verify` | `#8A6212` | unverified catalog entry, dark amber |

The extrapolated share is **not a separate hue**. It is `--measured` at 26% alpha with a 45°
hatch overlay. Same dollar, same colour, less confidence. Encoding it as a different colour would
imply a different kind of money.

Deliberately not used, because these are the three looks AI-designed pages currently default to:
cream background with high-contrast serif and terracotta accent; near-black with a single acid
green or vermilion; broadsheet hairline rules with zero border radius and dense columns.

`border-radius: 2px` maximum anywhere. No gradients. No shadows. No icon set.

## Typography

Three families, three jobs, no overlap. Load from Google Fonts with `display=swap`.

| Role | Family | Weights | Used for |
|---|---|---|---|
| Display | Bricolage Grotesque | 700, tracking `-0.02em` | page title, vendor names, dollar totals |
| Prose | Newsreader | 400, 500 | disclaimers, `baseCostNote`, error copy |
| Data | IBM Plex Mono | 400, 500 | runner classes, rates, minutes, catalog version, dates |

Prose gets a serif because the caveats are the product — they need a face you read rather than
scan. Data gets `font-variant-numeric: tabular-nums` so columns align.

Scale: 13 / 15 / 18 / 24 / 40 / 64 px. Only the page title and the top vendor's total go above 24.

## Layout

Single column, `max-width: 880px`, centred, with a generous left rule. No sidebar. No grid of
cards.

```
┌──────────────────────────────────────────────────────┐
│  ci-cost                              catalog v0.3.0 │
│                                                      │
│  What does this repo's CI cost?                      │  display 40
│  ┌────────────────────────────────┐ ┌──────────────┐ │
│  │ owner/repo                     │ │ Estimate     │ │
│  └────────────────────────────────┘ └──────────────┘ │
│  window: [30 days ▾]                                 │
├──────────────────────────────────────────────────────┤
│  MEASURED                                            │  mono 13, tracked
│  1,050 min over 3.1 days · 120 runs · 340 jobs       │
│  public repo · ×9.7 to reach a month                 │
│  ▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░     │  ← signature
│  measured        extrapolated                        │
├──────────────────────────────────────────────────────┤
│  github-actions                            $  71.00  │
│  ▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░      │
│  per-minute · snapshot 2026-08-02              ▸     │
│  ─────────────────────────────────────────────────   │
│  depot                                     $  38.40  │
│  ▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░      │
│  per-minute · 500 min/mo it can't run · unverified   │  rust + amber
│  ─────────────────────────────────────────────────   │
├──────────────────────────────────────────────────────┤
│  Rates are a snapshot from <date>. Verify before      │  Newsreader
│  acting on any figure here.                          │
└──────────────────────────────────────────────────────┘
```

## Signature element — the confidence bar

One horizontal bar, full row width, 6px tall, rendered under the measured summary and under
every vendor's dollar figure.

- Split at `1 / extrapolationFactor`. Solid `--measured` for the observed share; hatched 26% for
  the extrapolated share.
- A repo with 25 days of history shows a bar that is mostly solid. A repo with 1.3 days shows a
  sliver.
- `windowPossiblyTruncated` → a rust tick at the right edge, meaning the sample hit its cap.
- `lowConfidence` → the bar drops to 3px and the dollar figure renders in `--ink-muted`.

It is the same bar everywhere, so the eye learns it once and then reads every total through it.
This is the one place to spend boldness; everything else stays quiet.

Implement as a single `<ConfidenceBar>` component taking `{ extrapolationFactor, truncated,
lowConfidence }`. The hatch is a CSS `repeating-linear-gradient` at 45°, not an image.

## Motion

- Result rows: fade in and rise 6px, staggered 40ms, once.
- Row expansion: height transition 180ms `ease-out`.
- **No count-up animation on dollar figures.** Animating a number toward a value implies
  precision the number does not have.
- `@media (prefers-reduced-motion: reduce)` removes all of it.

## Accessibility floor

- Responsive to 360px: the bar and rows stack, the line-item table scrolls horizontally.
- Visible keyboard focus ring in `--measured`, 2px offset.
- Expandable rows are `<button>` with `aria-expanded` and `aria-controls`.
- Colour is never the only signal. `excluded` and `unverified` always carry a text label too.
- Contrast: `--ink-muted` on `--paper` must clear 4.5:1. Verify, do not assume.

## Done when

- [ ] `styles.css` defines every token above and nothing else defines a raw hex
- [ ] Fonts load with `display=swap` and a system fallback stack
- [ ] `<ConfidenceBar>` renders correctly for factors of 1.2, 9.7, and 23
- [ ] Reduced-motion media query verified in devtools
