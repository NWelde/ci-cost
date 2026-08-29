# e2e fixtures

`estimate.standard.json` was captured from a real `/graphql` response against `actions/checkout`
(a public repo with a Linux + macOS + Windows matrix, so it already exercises excluded line items,
`hasUnmodeledFees`, and `needsVerification` without hand-editing). Regenerate it whenever the
GraphQL schema changes:

```bash
npm run build && node packages/server/dist/index.js &
curl -s localhost:4000/graphql -H 'content-type: application/json' \
  -d @<(python3 -c "import json; print(json.dumps({'query': open('QUERY_FILE').read(), 'variables': {'repo': 'actions/checkout', 'windowDays': 30}}))") \
  | python3 -m json.tool > e2e/fixtures/estimate.standard.json
```

(the query string is `api.ts`'s `ESTIMATE_QUERY`, in full.)

`estimate.lowConfidence.json`, `estimate.excluded.json`, and `estimate.credits.json` are derived
from `estimate.standard.json` by editing specific fields — see the comments at the top of each
`e2e/ui.spec.ts` block that uses them for exactly which fields were changed and why.

`estimate.noRuns.json` is **not** an `Estimate` payload. `resolvers.ts`'s `estimate` query throws
a `NO_RUNS`-coded `GraphQLError` when `sampled_run_count === 0` — there is no code path that
returns a success response with an empty usage profile. The fixture is the GraphQL error envelope
the client actually receives; it is used from `errors.spec.ts`, not `ui.spec.ts`.
