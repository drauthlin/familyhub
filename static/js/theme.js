// Keeps a kiosk page on the right theme (M16).
// - Every 10 minutes, ask the server which theme should be showing; reload if it changed
//   (a page left open overnight would otherwise keep yesterday's theme).
// - During a parent's 30-second preview, reload when it ends so the page goes back.
// A reload never happens at night, while a PIN pad is open, or while a field has focus.
(function () {
  "use strict";
  const body = document.body;
  const url = body.dataset.themeUrl;
  if (!url || !body.classList.contains("kiosk")) return;

  const shown = body.dataset.theme;
  const POLL_MS = 10 * 60 * 1000;

  function safeToReload() {
    if (body.classList.contains("is-night")) return false;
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
      if (data.theme && data.theme !== shown) window.location.reload();
    } catch (error) {
      // Offline: try again next time.
    }
  }

  setInterval(check, POLL_MS);

  const preview = Number(body.dataset.themePreviewSeconds || 0);
  if (preview > 0) {
    setTimeout(function revert() {
      if (safeToReload()) window.location.reload();
      else setTimeout(revert, 5000);
    }, preview * 1000 + 500);
  }
})();
