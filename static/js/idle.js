// Person views return to the family view after the idle limit (kids: 2 minutes).
// The server enforces the same limit on every request; this just makes it prompt.
(function () {
  "use strict";
  const body = document.body;
  const seconds = Number(body.dataset.idleSeconds || 0);
  const url = body.dataset.idleUrl || "/";
  if (!seconds) return;

  let timer = null;
  const reset = () => {
    clearTimeout(timer);
    timer = setTimeout(() => window.location.assign(url), seconds * 1000);
  };
  ["pointerdown", "keydown", "wheel"].forEach((type) =>
    document.addEventListener(type, reset, { passive: true })
  );
  reset();
})();
