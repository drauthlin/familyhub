// Night mode: dim the kiosk inside the night window; a touch wakes it for a while.
// The first touch at night only wakes the screen; it never activates what is underneath.
(function () {
  "use strict";
  const body = document.body;
  const overlay = document.querySelector("[data-night-overlay]");
  if (!overlay) return;

  const tz = body.dataset.tz || undefined;
  const toMinutes = (hhmm) => {
    const [h, m] = (hhmm || "0:0").split(":").map(Number);
    return h * 60 + m;
  };
  const start = toMinutes(body.dataset.nightStart);
  const end = toMinutes(body.dataset.nightEnd);
  const wakeMs = Number(body.dataset.wakeSeconds || 60) * 1000;
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  let wakeTimer = null;

  function isNight() {
    const parts = fmt.formatToParts(new Date());
    const get = (t) => Number((parts.find((p) => p.type === t) || {}).value || 0);
    const now = get("hour") * 60 + get("minute");
    if (start === end) return false;
    return start < end ? now >= start && now < end : now >= start || now < end;
  }

  function update() {
    body.classList.toggle("is-night", isNight());
  }

  function wake() {
    body.classList.add("is-awake");
    clearTimeout(wakeTimer);
    wakeTimer = setTimeout(() => body.classList.remove("is-awake"), wakeMs);
  }

  // Touch on the dim overlay: wake only, swallow the event.
  overlay.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    event.stopPropagation();
    wake();
  });
  // Any interaction while awake keeps it awake.
  document.addEventListener("pointerdown", () => {
    if (body.classList.contains("is-awake")) wake();
  });

  update();
  setInterval(update, 30 * 1000);
})();
