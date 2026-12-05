// Live updates (milestone 13). The server sends a topic name over SSE when data
// changes ("shopping", "calendar", ...). Each panel marked data-live="topic ..."
// gets an htmx "live" event and re-fetches itself; panels keep their timers as a
// fallback. No data travels over this stream, only "refresh now".
(function () {
  "use strict";
  const url = document.body.dataset.liveUrl;
  if (!url || !window.EventSource || !window.htmx) return;

  const TOPICS = ["calendar", "weather", "shopping", "notes", "points"];
  const timers = {};

  const refresh = (topic) => {
    // Coalesce bursts: one refresh per topic per half second.
    clearTimeout(timers[topic]);
    timers[topic] = setTimeout(() => {
      document.querySelectorAll("[data-live]").forEach((el) => {
        if (el.dataset.live.split(" ").includes(topic)) htmx.trigger(el, "live");
      });
    }, 500);
  };

  let opened = false;
  const source = new EventSource(url);
  source.addEventListener("hello", () => {
    // After a reconnect, changes may have been missed: refresh everything once.
    if (opened) TOPICS.forEach(refresh);
    opened = true;
  });
  source.addEventListener("busy", () => source.close());
  TOPICS.forEach((topic) => source.addEventListener(topic, () => refresh(topic)));
  window.addEventListener("pagehide", () => source.close());
})();
