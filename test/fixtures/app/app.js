// A TV app as small as the tests need: it logs the key codes it gets, shows
// what its storage held when it started and marks when it is ready.
window.codes = [];
document.addEventListener("keydown", function (event) {
  window.codes.push(event.keyCode);
});
window.startedWith = localStorage.getItem("seeded");
performance.mark("app-ready");
