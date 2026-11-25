// Rule Bucket starts dark (D-008). The vendored ui/theme.js follows the device's
// light/dark setting until the user picks a theme; this runs right after it and, when
// nothing is stored yet, switches to dark before first paint. A choice made with the
// theme button is stored by theme.js under the same key and still wins.
(function () {
  var stored = null;
  try { stored = localStorage.getItem("rl-theme"); } catch (e) { /* storage unavailable */ }
  if (stored !== "light" && stored !== "dark") document.documentElement.dataset.theme = "dark";
})();
