# Security

## Reporting a vulnerability

Report vulnerabilities privately through a GitHub security advisory:
<https://github.com/voidnpe/tv-harness/security/advisories/new>. Please do
not open public issues for vulnerabilities.

You get an answer within 7 days. We publish the advisory with the fix and
credit you unless you ask us not to.

## What the harness trusts

tv-harness is a development tool. It runs the app you give it with a TV's
freedoms, not a browser's:

- The page runs without CORS, as a TV app allowed to reach any origin.
- The app's Web Services run as Node.js processes under your user, with
  `/home/owner` mapped to a folder of the profile.
- `shot`, `key`, `eval` and `perf` drive the page over the Chrome DevTools
  Protocol on `127.0.0.1`. Anything on this computer that reaches that port
  can run JavaScript in the app.

So run only apps you trust, as you would install them on your own TV. A
way for an app or a web page to escape these limits, or to reach the
harness's ports from another computer, is worth reporting.

## Private profiles

A private profile can hold an app's saved storage, sign-ins included, and
`run --record` saves the app's internet traffic next to it. Both live in
`~/.local/share/tv-harness/profiles/`, readable by their owner only, and
never belong in this repository. `readOnlyHosts` keeps a real account from
being changed while you try features; it is a guard against mistakes, not a
security boundary.
