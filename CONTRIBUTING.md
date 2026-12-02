# Contributing

Thanks for helping. Report vulnerabilities privately as described in
[SECURITY.md](SECURITY.md), never in a public issue.

## Getting started

```sh
npm ci
npx playwright-core install chromium
npm run check
```

`npm run check` runs Prettier, ESLint and the tests under the coverage gate.
It needs Node 20 or newer; CI runs 22 and 24.

## Commits

- Conventional Commits with a scope: `feat(run): ...`, `fix(render): ...`,
  `docs(readme): ...`, `ci(repo): ...`.
- The subject is lowercase and imperative. The body is plain prose, about 72
  columns: what was missing, why, and what the change does not touch.
- One concern per commit, and every commit passes `npm run check` on its own.
- New behaviour and every fixed bug come with a test that fails without the
  change.

## Profiles and measurements

A change to a built-in profile's `performance` figures or to a budget says
in its body what it was measured against: the TV, the app build, the keys
and the numbers before and after. Nothing from a private profile (storage,
recordings, account hosts) goes into the repository.
