// After adding a passkey, reload the sign-in methods page so it shows up.
document.addEventListener("otp_webauthn.register_complete", () => {
  window.setTimeout(() => window.location.reload(), 600);
});
document.addEventListener("otp_webauthn.register_failed", (event) => {
  const detail = event.detail && event.detail.response;
  if (detail && detail.status === 403) {
    // Most likely "confirm it's you first".
    window.location.assign("/account/confirm?next=" + encodeURIComponent(window.location.pathname));
  }
});
