# Public Lists Page and "Add Item" from a List Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Visitors opening the site see everyone's public lists by person and can reserve on them at `/p/<id>`; lists are private by default with a per-list switch; the owner's list page gets an "Add new item" button that pre-ticks that list.

**Architecture:** `Wishlist.is_public` (migration 0003, existing rows private). A new `public` blueprint (`wishlist/views/public.py`) serves the directory and `/p/<id>` by reusing the guest-view helpers and templates in `shared.py`, which become endpoint-agnostic through an `ep` template variable (`"shared"` or `"public"`). Owner UI changes stay in `member.py` and its templates.

**Tech Stack:** Flask, SQLAlchemy 2, Alembic, Jinja, Flask-Babel, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-public-lists-design.md`

## Global Constraints

- Follow CLAUDE.md: domain functions commit, views don't; every POST form has the `csrf_token` hidden input; every user-visible string through `_()`, then `make i18n-update` and fill Polish `msgstr` (no fuzzy); `make test` green at the end of every task.
- Private by default: new lists `is_public=False`; migration 0003 adds `wishlist.is_public` (NOT NULL, `server_default` false) so every existing list is private.
- Visibility is posted as radio `visibility` with values `private`/`public`; anything other than exactly `public` (missing, empty, garbage) means private.
- Public addresses: list `/p/<int:wl_id>`, item `/p/<int:wl_id>/items/<int:item_id>`, POST `.../reserve`, `.../cancel`. Directory: `/` for anonymous visitors and `/all` for everyone. External links built from `BASE_URL` (`get_base_url()`), never the request host.
- A list that is not public → 404 on every `/p/` route (GET and POST), rendered with `link_invalid.html` like `/s/`.
- Logged-in owner on any `/p/` route of their own list → redirect to `member.list_view` (never sees reservation state).
- Directory shows people by first name only (`name.split()[0]`), sorted by full name case-insensitively; their public lists sorted by name; people with no public lists not shown; per list: name, theme, live (not soft-deleted) item count; lists with zero live items still shown.
- Every response gets `X-Robots-Tag: noindex, nofollow` and `base.html` gets `<meta name="robots" content="noindex, nofollow">` (app-wide: nothing in this app should be indexed; a superset of the spec's "public pages").
- Share links, reservations logic and admin reveal unchanged.

## Review Focus

1. A list switched to private while a visitor has its `/p/` page open → the next GET or reserve POST is 404 and no reservation is created. Test in Task 2.
2. An item that is soft-deleted, or that is only in a private list, requested through a public list's `/p/<a>/items/<id>` → 404; the same item in public list A and private list B is reachable through A only. Test in Task 2.
3. The owner, logged in, opening or POSTing to `/p/` routes of their own list → redirect to the owner page, no reservation created, no "Reserved" text. Test in Task 2.
4. A stale/hand-made list form without the `visibility` field → list ends up private, never public. Test in Task 3.
5. `/items/new?list=` with garbage, another member's list or a deleted list → GET 404 (or ignored for garbage); a POST whose `return_list` is no longer owned still saves the item and redirects home, never 500. Test in Task 4.

---

### Task 1: `is_public` column, migration, domain functions

**Files:**
- Modify: `wishlist/models.py` (Wishlist), `wishlist/catalog.py` (`create_wishlist`, `update_wishlist`, new `public_directory`), `wishlist/sharing.py` (new `public_link`)
- Create: `wishlist/migrations/versions/0003_public_lists.py`, `tests/test_public_lists.py`, `tests/test_migration_0003.py`

**Interfaces:**
- Produces:
  - `Wishlist.is_public: Mapped[bool]` (`default=False`, `server_default=sa.false()`)
  - `catalog.create_wishlist(s, owner, *, name, description, theme=None, is_public: bool = False) -> Wishlist`
  - `catalog.update_wishlist(s, wl, *, name, description, theme, is_public: bool | None = None) -> Wishlist` (`None` = unchanged)
  - `catalog.public_directory(s: Session) -> list[tuple[User, list[Wishlist]]]` — ordering per Global Constraints
  - `catalog.live_item_count(wl: Wishlist) -> int`
  - `sharing.public_link(wl: Wishlist) -> str` = `f"{get_base_url()}/p/{wl.id}"`

- [ ] **Step 1: Write failing tests** in `tests/test_public_lists.py`:
  - `test_new_list_is_private_by_default` — `create_wishlist(db, user, name="L", description=None)` → `db.get(Wishlist, id).is_public is False`.
  - `test_update_sets_and_keeps_visibility` — `update_wishlist(..., is_public=True)` → True (read from `db`); then `update_wishlist(...)` without `is_public` → still True.
  - `test_public_directory_groups_sorts_and_hides` — users "zoe Z" (public "b", public "A", private "C"), "Adam Nowak" (only private), "bob B" (public, no items): result is `[(bob, [..]), (zoe, ["A", "b"])]` by names; Adam absent; private "C" absent.
  - `test_live_item_count_ignores_deleted` — list with 2 items, one `delete_item`d (use `catalog_mailer`) → 1.
  - `test_public_link_uses_base_url` — `sharing.public_link(wl) == f"{BASE}/p/{wl.id}"` with the app's configured base URL (inside `app.test_request_context()` if `get_base_url` needs it).
  In `tests/test_migration_0003.py`, mirror `test_migration_0002.py`: upgrade to `0002`, insert a user + wishlist, upgrade to head, assert the row's `is_public == 0`, and `compare_metadata` reports no diff.
- [ ] **Step 2:** Run `.venv/bin/pytest -q tests/test_public_lists.py tests/test_migration_0003.py` → FAIL (no `is_public`).
- [ ] **Step 3:** Implement the column, migration `0003` (`revision='0003'`, `down_revision='0002'`; `batch_alter_table` add column; downgrade drops it with `table_kwargs={'sqlite_autoincrement': True}` like 0002), and the functions above. `public_directory` loads public wishlists with owners in one query and groups in Python.
- [ ] **Step 4:** Run `make test` → all PASS.
- [ ] **Step 5: Commit** `feat: wishlist visibility (private by default) and public directory query`

---

### Task 2: Public blueprint — directory and `/p/<id>`

**Files:**
- Create: `wishlist/views/public.py`, `wishlist/templates/directory.html`, `tests/test_public_views.py`
- Modify: `wishlist/views/shared.py` (extract helpers, pass `ep`), `wishlist/templates/shared_list.html`, `shared_item.html` (`url_for(ep ~ '.view' ...)` etc.), `wishlist/views/member.py` (`home`: anonymous → directory), `wishlist/__init__.py` (register blueprint; 404 handler adds `"/p/"`; `X-Robots-Tag`), `wishlist/templates/base.html` (robots meta; brand always links to `/`; nav "All wishlists" for logged-in members; lang-switch `next` for POSTs under `shared.` or `public.` endpoints → that blueprint's `.view`), translations.

**Interfaces:**
- Consumes: `Wishlist.is_public`, `catalog.public_directory`, `catalog.live_item_count` (Task 1).
- Produces:
  - Blueprint `public` with endpoints `public.directory` (`GET /all`), `public.view`, `public.item`, `public.reserve`, `public.cancel` (routes per Global Constraints).
  - `public.render_directory() -> Response` (used by `member.home` for anonymous visitors, status 200).
  - In `shared.py`: `_render_grid(wl, ep)`, `_render_item(wl, item, ep, ...)`, `handle_reserve(wl, item, ep) -> Response`, `handle_cancel(wl, item, ep) -> Response` (bodies of today's `reserve`/`cancel`, redirecting to `url_for(f"{ep}.view", wl_id=wl.id)`), `_shared_item`, `_is_owner` reused by `public.py`. `_guest_page` passes `ep` to templates.

- [ ] **Step 1: Write failing tests** in `tests/test_public_views.py` (helper `_public(db, wl)` sets `is_public=True` via `update_wishlist`):
  - `test_anonymous_root_shows_directory` — `/` → 200, contains owner first name and list name, not the private list's name, not the owner's email or surname; link `href="/p/<id>"`.
  - `test_all_page_for_members_and_nav_link` — logged-in `other_user` gets home at `/` containing `href="/all"`; `/all` → 200 with the public list.
  - `test_public_list_grid_and_reserve_flow` — anonymous `GET /p/<id>` → 200, item shown, `Cache-Control: no-store`, guest cookie set; POST reserve `{"name": "Mom"}` → 302 to `/p/<id>`; second client sees `Reserved` and not `Mom`.
  - `test_private_list_is_404_everywhere` (Review Focus 1) — public list, client loads it, owner switches it private; `GET /p/<id>`, `GET /p/<id>/items/<item>`, POST reserve → 404 with the invalid-link page; `Reservation` count 0.
  - `test_item_must_be_live_and_in_that_public_list` (Review Focus 2) — item in public A and private B: `/p/A/items/i` 200, `/p/B/items/i` 404; after soft delete (item reserved first, so it's soft-deleted) `/p/A/items/i` 404.
  - `test_owner_is_redirected_and_cannot_reserve` (Review Focus 3) — owner logged in: GET `/p/<id>` and item → 302 to `/lists/<id>`; POST reserve → 302, no reservation; also the directory page for the owner contains no "Reserved".
  - `test_robots_noindex` — any response has `X-Robots-Tag: noindex, nofollow`; `/` HTML contains `name="robots"`.
  - `test_lang_switch_on_public_post_returns_to_list` — after a 400 reserve (empty name), page's `next` hidden input value is `/p/<id>`.
  - existing `tests/test_shared_views.py` stays green unchanged.
- [ ] **Step 2:** Run `.venv/bin/pytest -q tests/test_public_views.py` → FAIL.
- [ ] **Step 3:** Implement. `directory.html` extends `base.html`: hero title "Wishlists" with a short line ("Pick a person to see what they're wishing for." or similar), one `<section>` per person (`<h2>` first name) with the existing `.list-cards` / `.list-card` markup from `home.html` (data-theme, name, item count, theme name, swatches) linking to `url_for('public.view', wl_id=...)`; empty state "No public wishlists yet." `public.py` access check: `wl is None or not wl.is_public` → `abort(404)`; owner → redirect before anything else. `shared_list.html` hero on `public.*` gets a back link "All wishlists" to `public.directory`. Add Polish translations.
- [ ] **Step 4:** Run `make test` → all PASS.
- [ ] **Step 5: Commit** `feat: public wishlists page and /p/ list address`

---

### Task 3: Visibility switch in the owner UI

**Files:**
- Modify: `wishlist/templates/_macros.html` (new `visibility_picker(value)` macro), `wishlist/templates/home.html` (New list form; card meta shows "Public"/"Private"), `wishlist/templates/list_owner.html` (edit form; when public, show the public link read-only with a copy button like the share link), `wishlist/views/member.py` (`list_create`, `list_edit`, `_render_list` passes `public_url`), translations.
- Test: `tests/test_member_lists_views.py` (add tests)

**Interfaces:**
- Consumes: `create_wishlist(..., is_public=)`, `update_wishlist(..., is_public=)`, `sharing.public_link` (Task 1); `/p/` routes (Task 2).
- Produces: form field `visibility` (`private`|`public`), template var `public_url: str | None`.

- [ ] **Step 1: Write failing tests:**
  - `test_new_list_form_defaults_to_private` — GET `/` (member) has the `visibility` radio with `value="private"` checked; POST `/lists` `{"name": "L"}` → list private; POST with `visibility=public` → public.
  - `test_edit_switches_visibility` — POST `/lists/<id>/edit` with `visibility=public` → public and the list page shows `/p/<id>` built from BASE_URL; again with `visibility=private` → private, `/p/<id>` 404 for a guest, link no longer shown.
  - `test_missing_or_bad_visibility_means_private` (Review Focus 4) — public list; edit POST without `visibility` → private; with `visibility=yes` → private.
  - `test_validation_error_keeps_chosen_visibility` — edit POST with empty name and `visibility=public` → 400, re-rendered form has `public` checked, DB unchanged.
- [ ] **Step 2:** Run those tests → FAIL.
- [ ] **Step 3:** Implement. Radio labels: "Private — only people you send the share link to" / "Public — shown on the main page for everyone". Fieldset legend "Who can see this list". On the edit form, the checked value comes from the posted form, falling back to the list's current state.
- [ ] **Step 4:** Run `make test` → all PASS.
- [ ] **Step 5: Commit** `feat: private/public switch for lists`

---

### Task 4: "Add new item" from a list

**Files:**
- Modify: `wishlist/templates/list_owner.html` (button in the Items section head, `role="button"` link like home's "Add gift", to `url_for('member.item_new', list=wl.id)`), `wishlist/views/member.py` (`item_new`, `_save_item`, `_render_form`), `wishlist/templates/item_form.html` (hidden `return_list`; back link and Cancel go to the list when set), translations.
- Test: `tests/test_member_items_views.py` (add tests)

**Interfaces:**
- Consumes: `catalog.get_owned_wishlist`.
- Produces: `GET /items/new?list=<id>`; hidden form field `return_list`; helper `_return_list(user, value: str | None) -> Wishlist | None` (None for missing, non-numeric, out of `MAX_ID` range, or not owned).

- [ ] **Step 1: Write failing tests:**
  - `test_list_page_has_add_item_button` — list page contains `href="/items/new?list=<id>"`.
  - `test_new_item_from_list_preticks_only_that_list` — member with lists A, B: `GET /items/new?list=A` → A's checkbox `checked`, B's not; hidden `return_list` = A.
  - `test_save_returns_to_list_and_respects_unticking` — POST `/items/new` with `wishlist_ids=[B]`, `return_list=A`, name "Lamp" → 302 to `/lists/A`; item in B only.
  - `test_return_list_survives_find_pictures` — POST with `action=find` (monkeypatch `pictures.inspect_page`) → re-rendered form still has `return_list` A.
  - `test_bad_list_param` (Review Focus 5) — `?list=abc` → 200 form with nothing ticked; `?list=<other member's list>` → 404; POST with `return_list=<other member's list>` or a deleted list → item saved, 302 to `/`.
- [ ] **Step 2:** Run those tests → FAIL.
- [ ] **Step 3:** Implement. GET builds `MultiDict([("wishlist_ids", str(wl.id)), ("return_list", str(wl.id))])` when `list` names an owned list (non-numeric → ignore; numeric but not owned → `abort(404)` via `get_owned_wishlist`). After a successful save, redirect to `member.list_view` if `_return_list` resolves, else `member.home`. Button label "Add new item".
- [ ] **Step 4:** Run `make test` → all PASS.
- [ ] **Step 5: Commit** `feat: add a new item straight from a list page`
