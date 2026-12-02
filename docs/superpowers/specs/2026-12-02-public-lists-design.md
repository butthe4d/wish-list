# Public Lists Page and "Add Item" from a List — Short Design

Date: 2026-12-02
Status: approved (user: "i approve.")

## Intent

Family and friends should be able to open the plain site address and browse
everyone's wishlists without needing a share link, while lists their owners
keep private never appear there. Adding a gift while looking at a list should
start from that list.

## Goals

1. **Main page for visitors (not logged in):** shows every person who has at
   least one public list, each with their public lists as cards (name, theme,
   gift count). Anyone who opens the site address can see it (user's decision).
   Tapping a card opens the list's public address.
2. **Public list address** `/p/<list_id>` (approach 1, chosen by the user):
   the same gift grid and detail panel as the guest share view, with the same
   reserving, the same "owner never sees reservations" rule (logged-in owner is
   redirected to their owner page) and the list's theme. Access rule: the list
   is public; otherwise 404 (same as an unknown list). Making a list private
   again closes this address at once; share links keep working.
3. **Private switch:** per list, on the list edit page and in the "New list"
   form. **Private by default** — new lists and all existing lists start
   private (user's decision); the migration sets every existing list private.
4. **Logged-in members** still get their home page at `/`; the top bar gets an
   "All wishlists" link to the public main page (at `/lists` or similar) so
   members can browse and reserve on others' public lists like any guest.
5. **"Add new item" button on the owner's list page:** opens the normal item
   form with this list's checkbox pre-ticked; other lists can be ticked/unticked.
   After saving, return to that list page.

## Non-goals / anti-goals

- No changes to share links, reservations logic, or admin reveal rules.
- A private list must never be reachable through `/p/<id>` nor listed anywhere
  public; a public page must never show reservation state to the list owner or
  reserver names to anyone.
- No search engine indexing: public pages send `noindex` (builder's call, see
  below).

## Approaches considered

1. Separate public address reusing the guest view — chosen.
2. Cards linking to share links — rejected: publishes share keys; making a list
   private wouldn't revoke links already seen.

## Builder's calls (flagged for review)

- Public pages include `<meta name="robots" content="noindex">` and the
  `X-Robots-Tag: noindex` header, since the site is reachable from the internet.
- People shown on the main page by their first name only (like the guest view
  shows today), sorted by name; members without public lists don't appear.
- Soft-deleted items never shown; lists with no live items still appear (with
  "no gifts yet").
- Guest reservations on public lists use the same guest cookie as share links.

## Left to the builder

Exact routes for the main page vs. member home, card layout within design A,
wording (en + pl), test structure.
