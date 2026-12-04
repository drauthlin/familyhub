// Add-event form: quick day buttons, all-day toggle, and the "who is it for" field
// that only applies to the family calendar. Works without JS too (server validates).
(function () {
  "use strict";
  const form = document.querySelector("[data-event-form]");
  if (!form) return;

  const dayInput = form.querySelector("input[name=day]");
  const chips = form.querySelectorAll("[data-set-day]");
  const markChips = () =>
    chips.forEach((c) => c.classList.toggle("is-on", c.dataset.setDay === dayInput.value));
  chips.forEach((chip) =>
    chip.addEventListener("click", () => {
      dayInput.value = chip.dataset.setDay;
      markChips();
    })
  );
  dayInput.addEventListener("change", markChips);
  markChips();

  const allDay = form.querySelector("[data-all-day]");
  const timed = form.querySelectorAll("[data-timed]");
  const syncTimed = () => timed.forEach((el) => (el.disabled = allDay.checked));
  allDay.addEventListener("change", syncTimed);
  syncTimed();

  const forPerson = form.querySelector("[data-for-person]");
  const calendar = form.querySelector("[data-calendar]");
  if (forPerson && calendar) {
    const syncFor = () =>
      (forPerson.hidden = calendar.value !== forPerson.dataset.familyCalendar);
    calendar.addEventListener("change", syncFor);
    syncFor();
  }
})();
