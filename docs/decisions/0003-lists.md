# ADR 0003: Where lists live (shopping list and family notes)

- Status: Accepted with milestone 8 (Scott reviews in the PR)
- Date: 2026-12-04

## Context

Phase 2 item 3 is "Lists: shopping list and family notes (HA to-do entities or local, decide in an ADR)". Home Assistant has a to-do platform: `todo.*` entities with `get_items`, `add_item`, `update_item`, `remove_item` and `remove_completed_items` actions. Its built-in Shopping List integration creates `todo.shopping_list`, and the Google Tasks integration exposes each Google Tasks list as a `todo.*` entity. HA Assist already understands "add milk to the shopping list". CLAUDE.md says HA is the integration engine and all HA access goes through one adapter.

The family coordinates on Discord and already talks to a Claude bot there to manage the shopping list. Whatever stores the list has to be easy for that bot to read and add to, without the hub growing new outbound connections (CLAUDE.md: none beyond HA without asking).

The two lists are different shapes:

- **Shopping list:** short items, checked off at the store, often from a phone. Other tools (HA app, voice, Google Tasks) should see the same list.
- **Family notes:** a message board ("Grandma's flight lands 3:15", "Library books due Friday"). Notes need an author, a person's color, pinning and an expiry. Nothing outside the hub needs to read them.

## Decision

1. **Shopping list: an HA to-do entity.** The app reads and writes `SHOPPING_LIST_ENTITY` (default `todo.shopping_list`) through the adapter's to-do methods. HA owns the data. Pointing the setting at a Google Tasks list instead needs no code change.
2. **Family notes: local, in Postgres** (milestone 9). Notes are a `Note` model in this app, so they can carry an author profile, color, pinned flag and expiry, and they keep working when HA is down.
3. **Kiosk access.** The shopping list opens from the family view without a PIN: anyone at the door can add or check off milk. Items carry no author. Shopping list changes are not audit-logged, because CLAUDE.md scopes the audit log to chore approvals, screen-time changes and settings changes. Notes (milestone 9) do record their author.
4. **One shopping list, shared with Discord.** Because HA holds the list, the Discord bot can use the same `todo.shopping_list` through HA's REST API (`todo.get_items`, `todo.add_item`, `todo.update_item`) with its own HA token. The hub, the HA app, voice and the bot then all see one list, and the hub makes no Discord calls. How the bot connects is a separate, proposed milestone (see the plan's Roadmap), to be agreed with Scott before it is built.
5. **Items are addressed by UID**, never by name, so two "Milk" items can't be confused.

## Consequences

- When HA is down, the shopping list page shows "offline" and nothing can be added; there is no local queue. That is acceptable for a list that is almost always edited at home, and it avoids two copies of the truth.
- Phone access to the shopping list comes for free through the HA app until the hub's PWA lands (milestone 14).
- The Discord bot needs its own HA user and long-lived token (not `hub-service`), so its access can be limited and revoked on its own.
- Phase 4 voice ("add eggs to the shopping list") works through HA Assist with no work here.
- Item order is HA's order. The kiosk shows open items first, then checked ones.
- If notes later need to appear on phones before the PWA, they could be mirrored to an HA to-do list; nothing here prevents that.
