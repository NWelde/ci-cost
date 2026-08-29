# lockin: confidence-bar

When `<ConfidenceBar extrapolationFactor truncated lowConfidence />` is rendered, it renders one
horizontal bar whose solid/hatched split reflects `1/extrapolationFactor`, whose height and
confidence styling follow `lowConfidence`, and whose right-edge tick follows `truncated`.

## Files changed

- `ci-cost-web/packages/web/src/components/ConfidenceBar.tsx` — implementation. A single `<div
  data-testid="confidence-bar">` flex row containing a solid fill (`width: 100/factor%`,
  `background: var(--measured)`) and a hatched fill (the remainder, `backgroundImage:
  var(--hatch-extrapolated)`), height 6px normally / 3px when `lowConfidence` (also exposed via
  `data-low-confidence` and a `confidence-bar--low` class so a caller can color a companion dollar
  figure in `--ink-muted` without ConfidenceBar rendering any text itself), and an absolutely
  positioned right-edge tick (`var(--excluded)`) rendered only when `truncated`.
- `ci-cost-web/packages/web/src/components/ConfidenceBar.test.tsx` — written first, by a Sonnet
  subagent, before any implementation. Fixed the component's public DOM contract (test ids, prop
  shape, inline-style conventions) so the implementation had one unambiguous target rather than
  being reverse-engineered from a description.

## How the pieces connect

Consumers (task 05's page/vendor rows) will import `ConfidenceBar` and place it under the measured
summary and under every vendor's dollar figure, per the spec's "same bar everywhere" intent. It
reads no state and does no math beyond the split — `extrapolationFactor`, `truncated`, and
`lowConfidence` all come from already-computed pricing data upstream; this component never
computes or adjusts a number, only renders one. Colors are pulled from the `--measured`,
`--hatch-extrapolated`, and `--excluded` custom properties defined in the `design-tokens` feature
(`styles.css`) via `var(...)` — no hardcoded hex anywhere in the component, enforced by tests.

## Verification

- `npx vitest run src/components/ConfidenceBar.test.tsx`: 11/11 pass. Confirmed first that the
  test failed cleanly on "Cannot find module './ConfidenceBar.js'" against the nonexistent file —
  the correct kind of pre-implementation failure, not a bug in the test.
- Full suite (`npm run test` from `ci-cost-web` root): 31/31 pass (20 from `styles.test.ts` + 11
  from `ConfidenceBar.test.tsx`).
- `npm run typecheck` and `npm run build`: both clean.

## Deliberately left out

- No row expansion, fade-in/stagger animation, or any other page chrome — those belong to task 05
  (web client) and were out of scope for this component.
- No `prefers-reduced-motion` media query inside this component: it renders no transition or
  animation in the first place (asserted by tests), so there is nothing for that query to
  override. The reduced-motion rule from the Motion section applies to row fade-in/stagger, which
  lives in task 05, not here.
- The tick's exact width (2px) and the bar's `position: relative` container styling are
  implementation choices not pinned by the test contract; a future accessibility pass may want to
  reconsider the tick's contrast/size but that's out of scope for this run.

## Task 04 (design system) status

Both decomposed features are done: `design-tokens` (palette, type scale, font loading in
`styles.css`) and `confidence-bar` (the `<ConfidenceBar>` component). Checking task 04's own
"Done when" list against what exists:

- [x] `styles.css` defines every listed token and nothing else defines a raw hex (enforced by the
      styles.css tests + the ConfidenceBar tests asserting no literal hex in its inline styles)
- [x] Fonts load with `display=swap` and a system fallback stack
- [x] `<ConfidenceBar>` renders correctly for factors of 1.2, 9.7, and 23 (tested explicitly)
- [ ] Reduced-motion media query verified in devtools — **not done**. No `@media
      (prefers-reduced-motion: reduce)` block exists yet anywhere in `styles.css`, because the
      motion it would disable (row fade-in/stagger) doesn't exist yet either — that's task 05's
      web-client work, not task 04's design-system tokens. This checklist item can't be
      meaningfully satisfied until there's motion to guard.

## Next slice

Task 05 (web client) is next in the plan sequence: the actual page, vendor rows, and the
fade-in/stagger + reduced-motion media query that the deferred checklist item depends on.
