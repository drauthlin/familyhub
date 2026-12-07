# M16: Themes for seasons, holidays and events

Status: design approved by Scott (2026-12-05), pending review of this file. Roadmap item: "Themes for holidays, events and seasons" in [phase2-plan.md](../../phase2-plan.md). Stack stays as in [ADR 0001](../../decisions/0001-stack.md): server-rendered Django, no new dependency.

## Goal

The kiosk changes its look with the calendar: seasons, holidays, birthdays and family events, with a manual override for parents and an optional personal theme for each person. One spec, built as three PRs (A, B, C) that each work on their own.

| Stage | Delivers |
|-------|----------|
| A | Theme registry, season and holiday rules, parent override and preview, rendering, tests |
| B | Per-person themes after PIN, kid-friendly picker, parent lock |
| C | Profile birthdays, family events (`ThemeEvent`), birthday greeting on the family view |

## Rules that never change

- Per-person colors (`--who`) never change with a theme (CLAUDE.md).
- Contrast stays readable at 6 feet (tested, see below).
- Night mode dims over any theme.
- Every motif is secular: no crosses, nativity scenes, angels, saints or similar. Enforced by an emoji allowlist test.
- No new dependency and no new outbound call.

## Themes (code, not database)

`hub/themes/registry.py` holds frozen records: slug, display name, the CSS variables it overrides (`--bg`, `--panel`, `--panel-edge`, `--accent`, `--muted`), and an optional motif (a few emoji). Themes: Default (today's look); Winter, Spring, Summer, Autumn; New Year, Valentine's Day, St. Patrick's Day, Easter, Fourth of July, Halloween, Thanksgiving, Christmas; Birthday (stage C). Themes are dark-based; main text stays near-white.

A theme cannot change `--who`, the warning color, the main text color, sizes or spacing.

## Date rules (code)

`hub/themes/calendar.py`:

- **Season** for any date (the fallback, so there is always a theme).
- **Holiday** for any date, with a window around the day (for example Halloween Oct 25-31, Christmas Dec 18-26). Easter and Thanksgiving are computed with no library.
- **Birthday** from `Profile.birthday` (stage C).
- **Event** from `ThemeEvent` rows (stage C).

## Resolution

`active_theme(today, profile=None)` returns the theme and the reason. Order, highest first:

1. Manual override (a theme slug plus an optional end date, so it cannot stick forever).
2. Personal event: a birthday, then a `ThemeEvent` (the earliest start wins a tie).
3. Holiday.
4. Season.

On a person's own view after their PIN, their chosen theme comes first, unless a parent locked their choice, in which case the household theme applies. An unusable personal theme (unknown slug, a holiday theme on a kid, or a locked kid) is ignored and the household theme applies; an error during resolution still falls back to Default. The shared family view always uses the household theme. If a stored slug is not in the registry, or resolution raises, fall back to Default and log a warning; a bad row never blanks the kiosk.

## Rendering

- A context processor calls `active_theme()` for every kiosk page and the pager shell. The base template writes one `<style id="theme">:root{...}</style>` after `kiosk.css`, plus the motif and any greeting next to the household name. Pager fragments inherit it (same document).
- `theme.js` polls `/kiosk/theme` (tiny JSON: slug, plus an optional `greeting` only when a birthday greeting is showing) every 10 minutes. If the slug differs from the page's `data-theme`, or the greeting differs from its `data-theme-greeting`, and no PIN pad is open, and night mode is off, it reloads. Standalone pages already reload on idle.

## Tests

pytest against the mock adapter:

- Registry: every theme passes WCAG contrast (main text on background and panel at least 7:1, muted at least 4.5:1, accent on panel at least 3:1), never sets `--who`, and uses only allowlisted emoji.
- Date rules and precedence at edge dates: Dec 31 to Jan 1, a birthday on Christmas, Easter in a leap year, two birthdays on one day.
- Resolution with a profile, a lock, an expired override and an unknown slug.
- Rendering: the style block, `data-theme`, `/kiosk/theme`, and the reload guard attributes.
- Admin: parent-only, audit rows for every change, override expiry.

Not testable with pytest, checked by hand in a browser at 1920x1080 and reported in each PR: how each theme looks, the picker feel, night mode over a theme.

## Stage A: household themes

- Registry, season and holiday rules, `active_theme`, `/kiosk/theme`, style block, `theme.js`, contrast and emoji tests.
- Parent-only **Themes** page in `hub/parents`: what is active now and why, a manual override form with optional end date and a Clear button, and a **Preview** (shows a theme for 30 seconds, then reverts).
- Setting or clearing the override is audit-logged.

## Stage B: per-person themes

- `Profile.theme` (slug, optional) and `Profile.theme_locked`.
- A **Theme** button in a person's view opens a picker of big tiles (name, motif, swatch, each at least 56px). Kids see a short list (Default and the four seasons); parents see all themes.
- A parent can lock a kid's choice from People; the kid then sees "Locked by a parent" and the household theme applies.
- Picking and locking are audit-logged.

## Stage C: birthdays and events

- `Profile.birthday` (optional; only the month and day are kept, stored as a date in the fixed placeholder year 2000, so no birth year or age exists anywhere) and `Profile.show_birthday` (opt-in per person, default off, set by a parent), shown on the People page.
- A built-in Birthday theme with a confetti and cake motif. On the day, the family view shows a first-name greeting ("Happy birthday Brian"); two birthdays on one day name both. Only profiles with `show_birthday` count.
- `ThemeEvent`: name, start date, end date, theme slug, repeats yearly (for first day of school, Camp Quest week). Managed in an **Events** section on the Themes page; changes are audit-logged.

## Out of scope

Editing theme colors in admin, photos or custom backgrounds, sounds, animations, per-theme fonts or layouts, religious holidays and iconography, any new dependency or outbound call. The customizable widget layouts roadmap item is separate and will build on this theme system later.

## Risks

- Contrast across many themes: caught by the build-time test, not by eye.
- A reload during PIN entry: guarded by the open-PIN-pad check, with a test.
- Birthday visibility on the shared screen: opt-in per profile.

Branch: `m16-themes` for the spec and stage A; stages B and C get their own branches and PRs.
