# 05 — `packages/web`: the client

## Goal

A single-page client that turns `owner/repo` into a vendor ledger, with every caveat visible.

## Prerequisites

Tasks 03 and 04. The server runs on :4000 and returns real estimates.

## Files to create

```
packages/web/
├── package.json      vite, react, react-dom, typescript
├── tsconfig.json
├── vite.config.ts    proxy /graphql -> http://localhost:4000
├── index.html
└── src/
    ├── main.tsx
    ├── App.tsx
    ├── api.ts
    ├── styles.css
    └── components/
        ├── RepoInput.tsx
        ├── MeasuredSummary.tsx
        ├── ConfidenceBar.tsx
        ├── VendorRow.tsx
        ├── LineItemTable.tsx
        └── ErrorNotice.tsx
```

## `vite.config.ts`

Proxy `/graphql` to `http://localhost:4000` so dev and production both use the same relative URL
and the client never contains a CORS branch or an environment-dependent base URL.

## `api.ts`

One function: `fetchEstimate(repo: string, windowDays: number)`. A plain `fetch` POST to
`/graphql` with `{ query, variables }`. No client library, no cache, no codegen runtime.

Hand-write the TypeScript response types to match the schema. They are ~60 lines and they stay
readable; a codegen step for one query is not worth the build complexity.

On a GraphQL error response, read `errors[0].extensions.code` and throw a typed error carrying
that code and the message. The UI branches on the code, never on the message text.

## Components

**`RepoInput`** — a text input and an `Estimate` button, plus a window selector (7 / 30 / 90
days). Enter submits. Disabled while a request is in flight. Placeholder `owner/repo`.

**`MeasuredSummary`** — the measured block. Renders `measuredMinutes`, `sampledDays`,
`sampledRunCount`, `sampledJobCount`, visibility, and the extrapolation factor as `×9.7 to reach
a month`. Below it, a `ConfidenceBar`. This block sits above the vendors because the reader has
to see what was measured before seeing what it costs.

**`ConfidenceBar`** — per task 04.

**`VendorRow`** — vendor name (display face), total (display face, tabular), `ConfidenceBar`,
then a meta line in mono: pricing model, snapshot date, and any of:
- `excludedMonthlyMinutes > 0` → `"N min/mo it can't run"` in `--excluded`
- `hasUnmodeledFees` → `"has a fixed fee not priced here"` in `--verify`
- `needsVerification` → `"unverified"` in `--verify`

The row is a `<button>` that toggles a `LineItemTable`. Collapsed by default.

**`LineItemTable`** — runner class, monthly minutes, rate/min, monthly cost. Credit columns
(`creditsPerMinute`, `monthlyCredits`) appear only for credit-priced vendors. Excluded rows
render below in `--excluded` with a `not available` label instead of a cost. `baseCostNote`
renders under the table in the prose face.

**`ErrorNotice`** — takes an error code and renders the copy from the table in task 03, plus a
`Try again` button.

## States and copy

| State | Copy |
|---|---|
| Idle | Below the input: "Reads the last 30 days of Actions runs and prices the measured minutes against every vendor in the catalog." |
| Sampling | "Sampling run history…" — **no fake progress bar**. It is one GraphQL request; there is no honest percentage to show. |
| No runs | "No Actions runs in the last 30 days. Try a longer window, or a repo that runs CI." |
| Error | The message from the error-code table, then `Try again`. State what happened and what to do. Do not apologise. |
| Success, `lowConfidence` | Above the results: "Sampled 1.3 days of history. Monthly figures are that sample multiplied by 23." |
| Footer, always | The `disclaimer` string from the API, plus `catalog v{catalogVersion}`. |

Buttons keep their verb through the flow: `Estimate` produces a result headed "Estimate for
owner/repo". Never `Submit`.

## Do not

- Do not add Apollo, urql, Relay, or GraphQL codegen.
- Do not add a chart library. The confidence bar is CSS.
- Do not add a "cheapest vendor" badge, a savings figure, or a sort control. Ordering is not a
  ranking, and a badge would assert one.
- Do not use `localStorage` or any browser storage.
- Do not introduce a colour or font size not in task 04.

## Done when

- [ ] A real repo produces a full ledger against the local server
- [ ] Every state in the table above is reachable by hand
- [ ] Keyboard-only pass: input → window → estimate → expand a row → collapse, all with visible focus
- [ ] Clean at 360px width
- [ ] `npm run build -w @ci-cost/web` emits to `packages/web/dist`
