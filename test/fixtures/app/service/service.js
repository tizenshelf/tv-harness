// A Web Service as the TV runs it: it answers on a port of its own, which it
// logs and leaves in the shared folder, keeps a token in the app's private
// folder and notes when it is stopped.
var fs = require("fs");
var http = require("http");
var server;

module.exports.onStart = function () {
  fs.writeFileSync("/home/owner/apps_rw/Example001/data/token", "from the service");
  server = http.createServer(function (request, response) {
    response.writeHead(200, { "Content-Type": "text/plain" });
    response.end("service " + request.url);
  });
  server.listen(0, "127.0.0.1", function () {
    var port = server.address().port;
    fs.writeFileSync("/opt/usr/home/owner/share/worker-port", String(port));
    console.log("listening on " + port);
  });
};

module.exports.onStop = function () {
  fs.writeFileSync("/home/owner/share/worker-stopped", "yes");
};
