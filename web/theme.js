/* Fog Mode light/dark theme. Loaded in <head> before the stylesheet, so the page paints in the right
   colours straight away. A choice made with the theme button is saved on this device; with no choice
   saved, the theme follows the device setting (and changes with it). */
"use strict";
(function () {
  var KEY = "fogmode-theme";
  var device = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  var listeners = [];

  function saved() {
    try {
      var t = localStorage.getItem(KEY);
      return t === "light" || t === "dark" ? t : null;
    } catch (_) { return null; } // storage blocked: just follow the device
  }

  function current() {
    return saved() || (device && device.matches ? "dark" : "light");
  }

  function apply() {
    var t = current();
    document.documentElement.setAttribute("data-theme", t);
    listeners.forEach(function (fn) { fn(t); });
  }

  function toggle() {
    var next = current() === "dark" ? "light" : "dark";
    try { localStorage.setItem(KEY, next); } catch (_) { /* still switch for this visit */ }
    document.documentElement.setAttribute("data-theme", next);
    listeners.forEach(function (fn) { fn(next); });
    return next;
  }

  if (device) {
    var follow = function () { if (!saved()) apply(); };
    if (device.addEventListener) device.addEventListener("change", follow);
    else if (device.addListener) device.addListener(follow);
  }

  window.fogTheme = { current: current, toggle: toggle, onChange: function (fn) { listeners.push(fn); } };
  apply();
})();
