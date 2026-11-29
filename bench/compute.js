// Pure-JS workloads shared by the page and the Node service (ES5-safe).
(function (root) {
  function now() {
    return typeof performance !== "undefined" && performance.now ? performance.now() : Date.now();
  }
  function median(list) {
    var s = list.slice().sort(function (a, b) {
      return a - b;
    });
    return s[Math.floor(s.length / 2)];
  }
  function timeIt(fn, runs) {
    var out = [];
    for (var i = 0; i < runs; i++) {
      var t = now();
      fn();
      out.push(now() - t);
    }
    return Math.round(median(out) * 10) / 10;
  }
  // Like catalog/stream handling: build objects, sort, filter, JSON round trip.
  function objects() {
    var list = [];
    for (var i = 0; i < 60000; i++) {
      list.push({
        id: "tt" + ((i * 7919) % 100003),
        name: "Title " + i,
        year: 1950 + (i % 75),
        rating: ((i * 31) % 100) / 10,
        genres: ["a" + (i % 7), "b" + (i % 5)]
      });
    }
    list.sort(function (a, b) {
      return a.rating - b.rating || (a.name < b.name ? -1 : 1);
    });
    var kept = list.filter(function (x) {
      return x.year > 1990 && x.genres[0] !== "a3";
    });
    return JSON.parse(JSON.stringify(kept)).length;
  }
  // Like stream title parsing in scrapers: regex over many strings.
  function regex() {
    var re = /(\d{3,4}p)|\b(HDR10\+?|DV|x265|HEVC|AAC|DDP?5\.1|ITA|ENG)\b/gi,
      n = 0;
    for (var i = 0; i < 40000; i++) {
      var s =
        "Show.Name.S0" +
        (i % 9) +
        "E" +
        (i % 30) +
        ".2160p.WEB-DL.DDP5.1.HDR10.x265-GRP ITA ENG " +
        i;
      re.lastIndex = 0;
      while (re.exec(s)) n++;
    }
    return n;
  }
  function math() {
    var x = 0;
    for (var i = 1; i < 3000000; i++) x += Math.sqrt(i) * Math.sin(i);
    return x;
  }
  function run(runs) {
    runs = runs || 5;
    return { objects: timeIt(objects, runs), regex: timeIt(regex, runs), math: timeIt(math, runs) };
  }
  var api = { run: run, timeIt: timeIt, median: median, now: now };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Compute = api;
})(this);
