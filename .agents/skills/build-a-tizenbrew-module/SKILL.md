---
name: build-a-tizenbrew-module
description: Use when making, changing or debugging a TizenBrew or TizenShelf module for Samsung TVs - an app module, a site modification or a module with a service.
---

# Build a TizenBrew module

[docs/build-a-module.md](../../../docs/build-a-module.md) has a module that works, with each command.
Start from it.

Choose the kind (`packageType` in `package.json`):

| Kind      | For                   | Needs                                |
| --------- | --------------------- | ------------------------------------ |
| `app`     | Your own page         | `appPath`                            |
| `mods`    | A change to a website | `websiteURL`, and `main`, the script |
| `service` | Work without a page   | `serviceFile`                        |

Rules that a TV adds:

- The page must run on the oldest TV that you support. Tizen 3.0 has Chromium 47: ES5, no CSS grid,
  no custom properties, no flex `gap`. A service there runs on Node.js 4.
- One element always has the focus. Draw it clearly. Back on the first screen leaves the app.
- Text is read from three metres: 28 px and more on the 1920x1080 page.
- Keys other than the arrows, OK and Back arrive only when `keys` names them.
- In TizenShelf, a service reaches only the hosts that its catalog entry names.

Test with the skill run-a-tv-app. For a `mods` module the harness shows the start page, not the changed
website: test the script in a desktop browser first, then on an emulator (skill test-on-tizen-versions).
