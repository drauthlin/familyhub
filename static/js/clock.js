// Kiosk clock: ticks the server-rendered time in the household time zone.
(function () {
  "use strict";
  const root = document.querySelector("[data-clock]");
  if (!root) return;
  const tz = root.dataset.tz || undefined;
  const hmEl = root.querySelector("[data-clock-hm]");
  const periodEl = root.querySelector("[data-clock-period]");
  const dateEl = root.querySelector("[data-clock-date]");
  const timeFmt = new Intl.DateTimeFormat("en-US", { timeZone: tz, hour: "numeric", minute: "2-digit" });
  const dateFmt = new Intl.DateTimeFormat("en-US", { timeZone: tz, weekday: "long", month: "long", day: "numeric" });

  function tick() {
    const now = new Date();
    const parts = timeFmt.formatToParts(now);
    const get = (type) => (parts.find((p) => p.type === type) || {}).value || "";
    hmEl.textContent = `${get("hour")}:${get("minute")}`;
    periodEl.textContent = get("dayPeriod");
    dateEl.textContent = dateFmt.format(now);
  }

  tick();
  setInterval(tick, 1000);
})();
