# Build a TizenBrew module

From an empty folder to a tested TV app, without a TV. A module is a folder
with a `package.json` and a web page.
[TizenBrew](https://github.com/reisxd/TizenBrew) and
[TizenShelf](https://github.com/tizenshelf/tizenshelf) read the same format.

You need Node.js 22 or newer, Git, and the harness
([start here](../README.md#start)). The steps use two programs that are not
on npm. Give them short names for this terminal, with the folders where you
cloned them:

```sh
git clone https://github.com/tizenshelf/tizenshelf.git
(cd tizenshelf && npm ci && npm run build)
alias tizenshelf="node $PWD/tizenshelf/packages/cli/dist/cli.js"
alias tv-harness="node $PWD/tv-harness/bin/tv-harness.mjs"
```

## 1. Write the module

Make the folder `my-module` with two files. `my-module/package.json`:

```json
{
  "name": "my-module",
  "version": "1.0.0",
  "packageType": "app",
  "appName": "My module",
  "appPath": "app/index.html",
  "keys": ["ColorF0Red"]
}
```

`my-module/app/index.html`:

```html
<!doctype html>
<meta charset="utf-8" />
<title>My module</title>
<style>
  body {
    margin: 0;
    padding: 100px;
    background: #101418;
    color: #fff;
    font: 48px sans-serif;
  }
  button {
    margin-right: 40px;
    padding: 30px 60px;
    font: inherit;
  }
  button:focus {
    outline: 8px solid #ff8a4c;
  }
</style>
<h1>My module</h1>
<button id="play">Play</button><button id="about">About</button>
<p id="said"></p>
<script>
  var buttons = document.querySelectorAll("button");
  var at = 0;
  buttons[at].focus();
  document.addEventListener("keydown", function (event) {
    if (event.keyCode === 39) at = Math.min(at + 1, buttons.length - 1);
    if (event.keyCode === 37) at = Math.max(at - 1, 0);
    buttons[at].focus();
    if (event.keyCode === 13) document.getElementById("said").textContent = buttons[at].id;
    if (event.keyCode === 10009) tizen.application.getCurrentApplication().exit();
  });
</script>
```

Two things are different from a website:

- **The remote is the only input.** One element always has the focus, and it
  must be easy to see from the sofa. The arrow keys move it.
- **Back** (key code 10009) is yours. On the first screen it must leave the
  app.

## 2. Make it a TV app

```sh
tizenshelf pack my-module --out my-module.wgt
```

## 3. Run it

```sh
tv-harness run --app my-module.wgt
```

A window opens with your app. Press the arrow keys and `Enter`. The app runs
about as slowly as on a 2025 TV, so what feels slow here is slow on a TV.

## 4. Test it

From a second terminal (make the two short names there too):

```sh
tv-harness key ArrowRight
tv-harness key Enter --expect "#about:focus"
tv-harness eval "document.getElementById('said').textContent"
tv-harness shot module.png
```

The third command prints `"about"`. `--expect` names what must have the
focus. If something else has it, `Enter` is not sent: so a test never presses
the wrong button.

## 5. See if it is fast

```sh
tv-harness perf "ArrowLeft,ArrowRight"
```

`response` is the time from a key to the screen, in milliseconds. People
see a delay above about 100. [Measuring](measuring.md) explains the rest.

## 6. Run it as an old TV

```sh
tv-harness run --app my-module.wgt --profile tizen-3.0
```

This takes away the functions that a 2017 TV does not have. Newer JavaScript
syntax still runs in the harness, but not on that TV: keep to ES5, or let a
compiler make it.

## 7. Show it to people

`tizenshelf check my-module` runs the checks of the TizenShelf catalog.
[For developers](https://github.com/tizenshelf/tizenshelf/blob/main/docs/developers.md)
explains how to run the module on your TV and how to propose it.
