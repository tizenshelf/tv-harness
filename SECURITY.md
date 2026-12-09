# Security

## Report a vulnerability

Report a vulnerability privately, in a GitHub security advisory:
<https://github.com/tizenshelf/tv-harness/security/advisories/new>. Never open a
public issue for a vulnerability.

- We answer within 7 days.
- We publish the advisory with the fix.
- We credit you, unless you ask us not to.

## What the harness trusts

tv-harness is a development tool. It runs the app you give it with a TV's
freedoms, not a browser's:

- The page is not held to CORS for the origins its `<access>` rules allow,
  as on a TV; an app with `origin="*"` reaches any origin.
- The app's Web Services run as Node.js processes under your user, with
  `/home/owner` mapped to a folder of the profile.
- `shot`, `key`, `eval` and `perf` drive the page over the Chrome DevTools
  Protocol on `127.0.0.1`. Anything on this computer that reaches that port
  can run JavaScript in the app.

So run only apps that you trust, as you would on your own TV. Report a way
for an app or a web page to escape these limits. Also report a way to reach
the harness's ports from another computer.

## Private profiles

A private profile can hold an app's saved storage, sign-ins included.
`run --record` saves the app's internet traffic next to it. Both live in
`~/.local/share/tv-harness/profiles/`, readable by their owner only, and
never belong in this repository. `readOnlyHosts` keeps a real account
unchanged while you try features. It is a guard against mistakes, not a
security boundary.
