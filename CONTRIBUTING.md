# Contributing to tv-harness

How to measure a TV, report a difference from a real TV, or change the code.
By taking part, you agree to the [code of conduct](CODE_OF_CONDUCT.md).

[TizenShelf's CONTRIBUTING.md](https://github.com/tizenshelf/tizenshelf/blob/main/CONTRIBUTING.md)
is the main guide for all TizenShelf projects. This page covers what is special
to tv-harness.

## Ways to help

- **Measure your TV.** Run the [calibration benchmark](bench/README.md) on
  your TV model, and share the numbers in an issue. A new profile starts
  there.
- **Report a difference.** An app behaves one way on the TV and another way
  in the harness. Open a bug with both results.
- **Fill a gap.** sdbd, the package manager and AVPlay tracks are not
  emulated yet. Issues labelled
  [`good first issue`](https://github.com/tizenshelf/tv-harness/labels/good%20first%20issue)
  and [`help wanted`](https://github.com/tizenshelf/tv-harness/labels/help%20wanted)
  are a good start.

## Set up for development

1. Install Node.js 20 or newer. CI runs Node 24, and Node 22 once a week.
2. Fork the repository and clone your fork.
3. Install the dependencies: `npm ci`.
4. Install the browser: `npx playwright-core install chromium`.
5. Run the checks: `npm run check`.

`npm run check` runs Prettier, ESLint, the types of the Python in `emulators` and the tests, with a coverage gate.

The tests run the harness itself. They start headless browsers, a fixture
app and its Web Service on free ports, in a home folder of their own. So they can run
beside a harness that you use. They need `zip` and `unzip`. A server on
127.0.0.2 stands in for the internet, and Linux routes that address to the
machine. The browser measures the page code (`src/page/tv.js` and the
functions given to `page.evaluate`). It counts toward the coverage gate.

## Make a pull request

1. Make a branch from `main`.
2. Make your change, with a test that fails without it.
3. Run `npm run check`.
4. Commit with Conventional Commits: a scope and a lower-case, imperative
   subject, for example `fix(render): count tiles of hidden layers`. The
   body is plain prose of about 72 columns. It says what was missing, why,
   and what the change does not touch. One concern per commit, and each
   commit passes `npm run check` alone.
5. Open the pull request and fill in the template.

CI runs the full check and commitlint on each pull request. A maintainer
reviews it. A good first pull request does one thing, has a test, and says
how you checked it.

## Profiles and measurements

A change to a built-in profile's `performance` figures, or to a budget, says
in its body what it was measured against. Give the TV, the app build, the
keys, and the numbers before and after. Nothing from a private profile goes
into the repository: no storage, recordings or account hosts.

## Where to ask

Ask in an [issue](https://github.com/tizenshelf/tv-harness/issues). See
[SUPPORT.md](SUPPORT.md).

## Report a vulnerability

Never report a vulnerability in a public issue. See
[SECURITY.md](SECURITY.md).
