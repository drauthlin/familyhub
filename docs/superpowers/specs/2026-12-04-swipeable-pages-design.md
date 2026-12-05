# M15: Swipeable kiosk pages

Status: design approved by Scott (2026-12-04). Roadmap item: "Customizable screens and swiping between pages" (near-term part) in [phase2-plan.md](../../phase2-plan.md). Stack stays as in [ADR 0001](../../decisions/0001-stack.md): server-rendered Django, HTMX, no SPA.

## Goal

The shared kiosk screen becomes a set of full-screen pages the family can swipe between: **Home, Week, Shopping, Notes**. People, PINs and per-person views are unchanged. A person's view (chores, points) stays behind the PIN, reached by tapping their avatar.

## Structure and data flow

- `/` becomes the pager shell: a horizontal scroll-snap row of four full-screen panels, opening on Home. It still ends any person session, as the family view does today.
- Each panel's markup moves out of its page template into a reusable panel template (for example `kiosk/_panel_home.html`, `kiosk/_panel_week.html`, and the shopping and notes panels under `lists/`). The standalone pages (`/week`, `/lists/shopping`, `/lists/notes`) become thin wrappers that render the same panel, so there is no duplicated markup and phones, PWA deep links and the no-JS fallback keep working.
- Home renders inline for a fast first paint. Week, Shopping and Notes load through HTMX (`hx-trigger="load"`) from small fragment endpoints that reuse the existing context builders, so a slow HA calendar fetch cannot delay Home.
- Panels keep their existing refresh behavior (HTMX polling plus the `live` event) and their existing element ids (`#week-grid`, `#shopping-list`, ...). There is still exactly one `#modal` for the PIN pad.
- Access is unchanged: the shell and the fragments use the same kiosk-device rule as today's pages.

## Navigation and touch

- Swiping is native: `scroll-snap-type: x mandatory`, one panel per screen, no wrap-around, instant (no animation) under `prefers-reduced-motion`.
- A fixed tab bar sits at the top of the shell: Home, Week, Shopping, Notes, each at least 56px with an icon and a label. Tapping a tab slides to that panel and the active tab is highlighted. This replaces the roadmap's dots and arrows; there is no gesture-only navigation.
- In the pager, the Home panel's Shopping and Week buttons and each panel's "← Home" link are hidden. They stay in the standalone pages.
- Existing touch behavior is unaffected: taps on week prev/next, list items and PIN buttons work as before. Long lists scroll vertically with `overscroll-behavior-x: contain` so a vertical scroll never becomes a panel swipe. The week grid fits without horizontal scroll.
- The active panel syncs to the URL hash (`/#week`), so a reload or wake from night mode keeps the panel. Keyboard left and right arrows also switch panels.

## Night mode, idle, live updates, failures

- **Night mode:** one overlay and one `night.js` for the shell, covering the tab bar and every panel. The first touch at night only wakes the screen.
- **Idle:** after 300 seconds without a touch the pager returns to Home and clears the hash, client-side with no reload. Person-view timeouts are unchanged (kids 2 minutes, parents 5), and `/` always opens on Home.
- **Live updates:** unchanged. All panels share one document, so existing `data-live` refreshes reach every panel, including off-screen ones. Hidden panels keep polling on their existing timers (week 300s, shopping 120s); no visibility-based pausing.
- **Fragment load failure:** the panel shows "Couldn't load this page" with a 56px retry button. The other panels and the tab bar keep working. HA-offline fallbacks stay per panel.
- **No JavaScript:** the tab bar renders as plain links to the standalone pages.
- **Service worker:** unchanged. It precaches only `kiosk.css` and a few other assets (not the kiosk JS files), so `pager.js` needs no change.

## Testing

pytest against the mock adapter, in `tests/test_pager.py`:

- `/` renders four tabs, the Home panel inline, and the other three as lazy placeholders pointing at the fragment endpoints.
- Each fragment endpoint returns 200 with the expected panel content, requires an enrolled kiosk device in production mode, and returns the offline fallback when the adapter is down.
- The standalone pages still render the same panel markup and existing tests do not regress.
- `/` ends any person session; the shell carries the idle and night data attributes the JS reads.
- Tabs render as plain links (the no-JS fallback), and each lazy slot carries `data-slot` and `hx-trigger="load, retry"`. The retry button itself is created by `pager.js`, so it is checked by hand with the swipe feel.

The swipe feel, scroll-snap behavior and idle return cannot be tested with pytest; they are checked by hand in a browser at 1920x1080 before the PR, and the PR says what was and was not checked.

## Scope

In: the pager shell, four panels, tab bar, hash sync, idle return, retry state, tests.

Out: chores or other per-person pages in the pager; customizable widget layouts; per-person themes; pausing hidden panels; any new dependency or outbound call.

One PR, branch `m15-swipe-pages`.
