<h1 align="center">tv-harness</h1>

<p align="center">Build, test and measure apps for Samsung TVs on your computer, without a TV.</p>

<p align="center">
<a href="docs/commands.md"><b>Commands</b></a> ·
<a href="emulators/README.md"><b>Emulators</b></a> ·
<a href="docs/build-a-module.md"><b>Build a module</b></a>
</p>

<p align="center">
<a href="https://github.com/tizenshelf/tv-harness/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/tizenshelf/tv-harness/ci.yml?branch=main&label=CI" alt="CI"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/tizenshelf/tv-harness?label=licence" alt="Licence: MIT"></a>
</p>

<p align="center"><img src="https://raw.githubusercontent.com/tizenshelf/tv-harness/main/docs/assets/hero.jpg" alt="The TizenShelf store, a TV app, as the harness runs it: its Home screen at the TV's 1920x1080, with the focus on TizenTube. The picture is from the command shot."></p>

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

## Docs

[Build a module](docs/build-a-module.md) · [Commands](docs/commands.md) ·
[Measuring](docs/measuring.md) · [Profiles](docs/profiles.md) · [Real TVs](docs/remote-test-lab.md) · [Emulators](emulators/README.md) ·
[Contributing](CONTRIBUTING.md)

Run only apps that you trust: an app has a TV's freedoms here, not a
browser's. [What the harness trusts](SECURITY.md#what-the-harness-trusts).

## Licence

MIT ([LICENSE](LICENSE)). Not affiliated with Samsung. tv-harness builds on
[Playwright](https://playwright.dev) and Chromium.

Parts of this project are written with AI tools. A maintainer decides what
merges; tests and real TVs check it.
