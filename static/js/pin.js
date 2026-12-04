// PIN pad: collect 4 digits, then submit through HTMX. Cancel closes the pad.
(function () {
  "use strict";
  const modal = document.getElementById("modal");
  if (!modal) return;

  function close() {
    modal.innerHTML = "";
  }

  function render(form) {
    const value = form.querySelector("[data-pin-value]").value;
    form.querySelectorAll("[data-pin-dots] span").forEach((dot, i) => {
      dot.classList.toggle("is-filled", i < value.length);
    });
  }

  modal.addEventListener("click", (event) => {
    const form = event.target.closest("[data-pin-pad]");
    if (event.target.closest("[data-pin-cancel]")) return close();
    if (event.target.matches("[data-pin-backdrop]")) return close();
    if (!form) return;
    const input = form.querySelector("[data-pin-value]");
    if (!input) return;

    const key = event.target.closest("[data-digit]");
    if (key && input.value.length < 4) {
      input.value += key.dataset.digit;
      render(form);
      if (input.value.length === 4) {
        form.querySelectorAll("button").forEach((b) => (b.disabled = true));
        htmx.trigger(form, "submit");
      }
    } else if (event.target.closest("[data-pin-back]")) {
      input.value = input.value.slice(0, -1);
      render(form);
    }
  });

  // Close the pad if it sits untouched for 30 seconds.
  let timer = null;
  const reset = () => {
    clearTimeout(timer);
    if (modal.firstElementChild) timer = setTimeout(close, 30000);
  };
  document.body.addEventListener("htmx:afterSwap", reset);
  modal.addEventListener("pointerdown", reset);
})();
