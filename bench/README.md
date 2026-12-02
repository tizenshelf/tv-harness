# Calibration benchmark

Measures a TV against the harness with the same code. So a profile's
`performance` figures come from numbers, not guesses.

- Page (`index.html`, `runBench()`): JavaScript work like catalog and stream
  handling, building and restyling 400 cards, forced reflows, image decode and
  canvas readback, frame pacing while a row scrolls with focus moving, the same
  with a busy main thread, and network throughput.
- Service (`service/service.js`, `GET :2795/run?base=...`): the same
  JavaScript work on the Web Service's Node.js (where Nuvio's scrapers run),
  plus throughput and first-byte times to a few public hosts.

Serve this folder with a `big.bin` of about 30 MB (`head -c 31457280
/dev/urandom > big.bin`, not committed) and CORS allowed, then:

- TV: zip and sign the folder (package `TvHarness1`), and install it. Start it
  with DevTools. Set `localStorage.benchBase` to the server's address, and
  run `runBench()`. Read the service with `curl TV:2795/run?base=...`.
  Uninstall it afterwards. The service only downloads from the machine that
  asks: `base` must be an http(s) address of that machine, and redirects stay
  on the same host. It answers curl only: a request from a web page (one with
  an `Origin` header) is refused.
- Harness: `node bin/tv-harness.mjs run --app bench --profile tizen-9`, then
  `eval 'runBench()'` and `curl localhost:2795/run?base=...`.

Frame results: `p50`/`p95` frame interval in ms and the share of frames over
20 ms (`over20`, one missed vsync) and 34 ms (`over34`, two).
