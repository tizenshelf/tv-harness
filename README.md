# tv-harness

![The Settings screen of the TizenShelf store on a TV, rendered by the harness's Chromium at the TV's 1920x1080.](https://raw.githubusercontent.com/tizenshelf/tv-harness/main/docs/assets/hero.jpg)

Build, test and measure apps for Samsung TVs on your computer, without a TV.

[![CI](https://img.shields.io/github/actions/workflow/status/tizenshelf/tv-harness/ci.yml?branch=main&label=CI)](https://github.com/tizenshelf/tv-harness/actions/workflows/ci.yml)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/tizenshelf/tv-harness/codeql.yml?branch=main&label=CodeQL)](https://github.com/tizenshelf/tv-harness/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://img.shields.io/ossf-scorecard/github.com/tizenshelf/tv-harness?label=OpenSSF%20Scorecard)](https://scorecard.dev/viewer/?uri=github.com/tizenshelf/tv-harness)
[![Licence: MIT](https://img.shields.io/github/license/tizenshelf/tv-harness?label=licence)](LICENSE)
[![Conventional Commits](https://img.shields.io/badge/Conventional%20Commits-1.0.0-informational)](https://www.conventionalcommits.org/en/v1.0.0/)

## Start

You need Node.js 20 or newer. The harness is developed on Linux.

```sh
git clone https://github.com/tizenshelf/tv-harness.git
cd tv-harness
npm ci
npx playwright-core install chromium
node bin/tv-harness.mjs run --app path/to/App.wgt
```

Your app opens in a window, as a 2025 TV runs it: the TV's browser, its
`tizen` and `webapis` functions, and its speed. The keyboard is the remote:
arrows, `Enter` for OK, `Escape` for Back.
[All keys](docs/commands.md#keys).

## See, press, measure

From a second terminal:

```sh
node bin/tv-harness.mjs shot screen.png       # a picture at 1920x1080
node bin/tv-harness.mjs key ArrowDown 3       # press a key of the remote
node bin/tv-harness.mjs eval "location.href"  # run JavaScript in the app
node bin/tv-harness.mjs perf "ArrowDown*10"   # how fast each press shows on screen
```

## Real Samsung TVs, without a TV

`tvs` runs Samsung's own systems, Tizen 3.0 to 10, side by side. It downloads them, signs your app and
installs it.

```sh
emulators/tvs start 9
emulators/tvs view
emulators/tvs install path/to/App.wgt 9
```

![Seven Samsung TVs, Tizen 3.0 to 10, side by side in the browser. Each one shows the TizenShelf store.](https://raw.githubusercontent.com/tizenshelf/tv-harness/main/docs/assets/emulators.jpg)

`emulators/tvs share` opens the same view on your phone or another computer. [The emulators](emulators/README.md).

## Where to go next

| You want to                                   | Read                                     |
| --------------------------------------------- | ---------------------------------------- |
| Make a TizenBrew module, from an empty folder | [Build a module](docs/build-a-module.md) |
| See every command and option                  | [Commands](docs/commands.md)             |
| Find out why a screen is slow                 | [Measuring](docs/measuring.md)           |
| Run as another TV, or as your own             | [Profiles](docs/profiles.md)             |
| Test on Tizen 3.0 to 10, without a TV         | [Emulators](emulators/README.md)         |
| Work on it with an AI agent                   | [For agents](AGENTS.md)                  |
| Help the project                              | [Contributing](CONTRIBUTING.md)          |

Run only apps that you trust: an app has a TV's freedoms here, not a
browser's. [What the harness trusts](SECURITY.md#what-the-harness-trusts).

Parts of this project are written with AI tools. A maintainer decides what
merges; tests and real TVs check it.

## Licence

MIT ([LICENSE](LICENSE)). Not affiliated with Samsung. tv-harness builds on
[Playwright](https://playwright.dev) and Chromium.
