// Keeps a kiosk page on the right theme (M16).
// - Every 10 minutes, ask the server which theme should be showing; reload if it changed (or its birthday greeting changed)
//   (a page left open overnight would otherwise keep yesterday's theme).
// - During a parent's 30-second preview, reload when it ends so the page goes back.
// A reload never happens at night (unless the screen was woken for a preview), while a PIN pad is open, or while a field has focus.
(function () {
  "use strict";
  const body = document.body;
  const url = body.dataset.themeUrl;
  if (!url) return;

  const isKiosk = body.classList.contains("kiosk");
  const shown = body.dataset.theme;
  const shownGreeting = body.dataset.themeGreeting || "";
  const POLL_MS = 10 * 60 * 1000;

  // A preview revert may also run on a woken night screen; the poll never does.
  function safeToReload(allowAwakeNight) {
    const night = body.classList.contains("is-night");
    if (night && !(allowAwakeNight && body.classList.contains("is-awake"))) return false;
    const modal = document.getElementById("modal");
    if (modal && modal.children.length) return false;
    const el = document.activeElement;
    return !(el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
  }

  async function check() {
    if (!safeToReload()) return;
    try {
      const response = await fetch(url, { headers: { Accept: "application/json" }, cache: "no-store" });
      if (!response.ok) return;
      const data = await response.json();
      // A new theme, or a new birthday greeting on the same theme (one birthday after another).
      const greeting = data.greeting || "";
      if (data.theme && shown && (data.theme !== shown || greeting !== shownGreeting)) {
        window.location.reload();
      }
    } catch (error) {
      // Offline: try again next time.
    }
  }

  // /kiosk/theme only answers enrolled screens, so only the kiosk polls it.
  if (isKiosk) setInterval(check, POLL_MS);

  const preview = Number(body.dataset.themePreviewSeconds || 0);
  if (preview > 0) {
    const GIVE_UP_MS = 2 * 60 * 1000;
    const started = Date.now();
    setTimeout(function revert() {
      if (safeToReload(true)) window.location.reload();
      else if (Date.now() - started < preview * 1000 + GIVE_UP_MS) setTimeout(revert, 5000);
    }, preview * 1000 + 500);
  }
})();
