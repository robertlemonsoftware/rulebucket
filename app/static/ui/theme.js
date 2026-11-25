// Theme: follows prefers-color-scheme until the user picks one, then remembers it.
// Loaded in <head> (not deferred) so the theme is set before first paint.
(function () {
  var KEY = "rl-theme";
  var root = document.documentElement;

  function stored() {
    try { return localStorage.getItem(KEY); } catch (e) { return null; }
  }
  function system() {
    return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }
  function apply(theme) {
    root.dataset.theme = theme;
    var btn = document.querySelector("[data-theme-toggle]");
    if (btn) {
      var next = theme === "dark" ? "light" : "dark";
      btn.setAttribute("aria-label", "Switch to " + next + " theme");
      btn.setAttribute("title", "Switch to " + next + " theme");
    }
  }

  apply(stored() || system());

  document.addEventListener("DOMContentLoaded", function () {
    apply(root.dataset.theme);
    var btn = document.querySelector("[data-theme-toggle]");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var next = root.dataset.theme === "dark" ? "light" : "dark";
      try { localStorage.setItem(KEY, next); } catch (e) { /* storage unavailable */ }
      apply(next);
    });
  });
})();
