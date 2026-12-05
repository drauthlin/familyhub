// Swipeable kiosk pages (milestone 15). The browser does the swiping (CSS
// scroll-snap); this file keeps the tab bar, the URL hash, the idle return to Home
// and the retry button for a panel that failed to load in sync with it.
(function () {
  "use strict";
  const pager = document.querySelector("[data-pager]");
  if (!pager) return;

  const panels = Array.from(pager.querySelectorAll("[data-panel]"));
  const tabs = Array.from(document.querySelectorAll("[data-pager-tab]"));
  const names = panels.map((panel) => panel.dataset.panel);
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let current = "home";

  function scrollToPanel(name, smooth) {
    const panel = panels.find((p) => p.dataset.panel === name);
    if (!panel) return;
    pager.scrollTo({
      left: panel.offsetLeft,
      behavior: smooth && !reduceMotion.matches ? "smooth" : "auto",
    });
  }

  function setActive(name) {
    current = name;
    tabs.forEach((tab) => {
      const on = tab.dataset.pagerTab === name;
      tab.classList.toggle("is-active", on);
      if (on) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    });
    const hash = name === "home" ? "" : "#" + name;
    if (location.hash !== hash) {
      history.replaceState(null, "", location.pathname + location.search + hash);
    }
  }

  // Tabs are real links (the no-JS fallback); with JS they slide instead.
  tabs.forEach((tab) =>
    tab.addEventListener("click", (event) => {
      event.preventDefault();
      scrollToPanel(tab.dataset.pagerTab, true);
    })
  );

  // Restore the panel from the URL hash (reload, wake from night mode) BEFORE
  // observing, so the observer's first report does not clear the hash.
  const wanted = location.hash.slice(1);
  if (names.includes(wanted)) scrollToPanel(wanted, false);
  window.addEventListener("hashchange", () => {
    const name = location.hash.slice(1);
    scrollToPanel(names.includes(name) ? name : "home", false);
  });

  // The panel mostly in view is the active one, however it got there (swipe, tab, keys).
  const observer = new IntersectionObserver(
    (entries) =>
      entries.forEach((entry) => {
        if (entry.isIntersecting) setActive(entry.target.dataset.panel);
      }),
    { root: pager, threshold: 0.6 }
  );
  panels.forEach((panel) => observer.observe(panel));

  // Left/right arrow keys (handy with a keyboard on a laptop; ignored while typing).
  document.addEventListener("keydown", (event) => {
    if (event.target.closest && event.target.closest("input, textarea, select, [contenteditable]")) return;
    const modal = document.getElementById("modal");
    if (modal && modal.children.length) return; // PIN pad open
    const i = names.indexOf(current);
    if (event.key === "ArrowRight" && i < names.length - 1) scrollToPanel(names[i + 1], true);
    if (event.key === "ArrowLeft" && i > 0) scrollToPanel(names[i - 1], true);
  });

  // Idle: slide back to Home (no reload) after data-pager-idle-seconds without a touch.
  const idleSeconds = Number(document.body.dataset.pagerIdleSeconds || 0);
  let idleTimer = null;
  function resetIdle() {
    clearTimeout(idleTimer);
    if (!idleSeconds) return;
    idleTimer = setTimeout(() => {
      if (current !== "home") scrollToPanel("home", false);
      // Week goes back to the current week too, so it does not keep polling an old offset.
      if (window.htmx && document.getElementById("week-grid")) {
        htmx.ajax("GET", "/kiosk/week?w=0", { target: "#week-grid", swap: "outerHTML" });
      }
      resetIdle();
    }, idleSeconds * 1000);
  }
  ["pointerdown", "keydown", "wheel"].forEach((type) =>
    document.addEventListener(type, resetIdle, { passive: true })
  );
  document.addEventListener("scroll", resetIdle, { capture: true, passive: true });
  resetIdle();

  // A panel that fails to load shows a retry button; the other panels keep working.
  function failed(event) {
    const slot = event.target;
    if (!slot.matches || !slot.matches("[data-slot]")) return;
    slot.innerHTML =
      '<p class="panel-failed-text">Couldn’t load this page.</p>' +
      '<button type="button" class="nav-button" data-retry>Try again</button>';
  }
  document.addEventListener("htmx:responseError", failed);
  document.addEventListener("htmx:sendError", failed);
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-retry]");
    if (!button) return;
    const slot = button.closest("[data-slot]");
    slot.innerHTML = '<p class="panel-loading">Loading…</p>';
    htmx.trigger(slot, "retry");
  });
})();
