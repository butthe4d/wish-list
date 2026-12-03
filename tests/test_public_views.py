from conftest import login, make_user

from wishlist.catalog import (
    add_items_to_wishlist, create_wishlist, delete_item, update_wishlist,
)
from wishlist.keys import hash_key
from wishlist.models import Reservation


def _public(db, wl, is_public=True):
    update_wishlist(
        db, wl, name=wl.name, description=wl.description, theme=wl.theme, is_public=is_public
    )
    return wl


def _url(wl, item, action=None):
    base = f"/p/{wl.id}/items/{item.id}"
    return f"{base}/{action}" if action else base


def _owner_client(app, db, user):
    key = "owner-key"
    user.key_hash = hash_key(key)
    db.commit()
    c = app.test_client()
    login(c, key)
    return c


def test_anonymous_root_shows_directory(app, db, user, item_in_list):
    user.name = "Ania Kowalska"
    db.commit()
    _, wl = item_in_list
    _public(db, wl)
    create_wishlist(db, user, name="Secret plans", description=None)
    r = app.test_client().get("/")
    assert r.status_code == 200
    html = r.text
    assert "Ania" in html and "Birthday" in html
    assert "Secret plans" not in html
    assert "Kowalska" not in html and "ania@example.com" not in html
    assert f'href="/p/{wl.id}"' in html
    assert "Open your personal link to manage your own lists." in html


def test_all_page_for_members_and_nav_link(app, db, other_user, item_in_list):
    _, wl = item_in_list
    _public(db, wl)
    _, key = make_user(db, "Celina", "celina@example.com")
    c = app.test_client()
    login(c, key)
    home = c.get("/")
    assert home.status_code == 200 and "My lists" in home.text
    assert 'href="/all"' in home.text
    r = c.get("/all")
    assert r.status_code == 200 and "Birthday" in r.text and f'href="/p/{wl.id}"' in r.text
    assert "personal link" not in r.text
    assert app.test_client().get("/all").status_code == 200


def test_directory_empty_state(client):
    r = client.get("/all")
    assert r.status_code == 200 and "No public wishlists yet." in r.text


def test_public_list_grid_and_reserve_flow(app, db, item_in_list):
    item, wl = item_in_list
    _public(db, wl)
    c1 = app.test_client()
    r = c1.get(f"/p/{wl.id}")
    assert r.status_code == 200 and "Lamp" in r.text
    assert r.headers["Cache-Control"] == "no-store"
    assert any(h.startswith("guest=") for h in r.headers.getlist("Set-Cookie"))
    assert 'href="/all"' in r.text  # back to the directory
    assert c1.get(_url(wl, item)).status_code == 200
    r = c1.post(_url(wl, item, "reserve"), data={"name": "Mom"})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/p/{wl.id}")
    assert "Your reservation" in c1.get(f"/p/{wl.id}").text
    c2 = app.test_client()
    html = c2.get(f"/p/{wl.id}").text
    assert "Reserved<" in html and "Mom" not in html and "Your reservation" not in html
    r = c1.post(_url(wl, item, "cancel"))
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/p/{wl.id}")
    assert db.query(Reservation).count() == 0


def test_private_list_is_404_everywhere(app, db, item_in_list):
    item, wl = item_in_list
    assert app.test_client().get(f"/p/{wl.id}").status_code == 404  # private by default
    _public(db, wl)
    c = app.test_client()
    assert c.get(f"/p/{wl.id}").status_code == 200
    _public(db, wl, is_public=False)
    for r in (
        c.get(f"/p/{wl.id}"),
        c.get(_url(wl, item)),
        c.post(_url(wl, item, "reserve"), data={"name": "Mom"}),
        c.post(_url(wl, item, "cancel")),
    ):
        assert r.status_code == 404
        assert "Lamp" not in r.text and "Birthday" not in r.text
        assert "Link not valid" in r.text  # the same invalid-link page as /s/
    assert app.test_client().get("/p/999999").status_code == 404
    assert db.query(Reservation).count() == 0


def test_item_must_be_live_and_in_that_public_list(app, db, user, item_in_list, catalog_mailer):
    item, a = item_in_list
    _public(db, a)
    b = create_wishlist(db, user, name="B", description=None)
    add_items_to_wishlist(db, b, [item.id])
    other = _public(db, create_wishlist(db, user, name="Other", description=None))
    c = app.test_client()
    assert c.get(_url(a, item)).status_code == 200
    assert c.get(_url(b, item)).status_code == 404
    assert c.get(_url(other, item)).status_code == 404  # public, but the item is not in it
    assert c.post(_url(other, item, "reserve"), data={"name": "Mom"}).status_code == 404
    assert db.query(Reservation).count() == 0
    assert c.post(_url(a, item, "reserve"), data={"name": "Mom"}).status_code == 302
    delete_item(db, item)  # reserved, so only soft-deleted
    assert c.get(_url(a, item)).status_code == 404
    assert "Lamp" not in c.get(f"/p/{a.id}").text
    assert c.post(_url(a, item, "cancel")).status_code == 404


def test_owner_is_redirected_and_cannot_reserve(app, db, user, item_in_list):
    item, wl = item_in_list
    _public(db, wl)
    guest = app.test_client()
    guest.get(f"/p/{wl.id}")
    guest.post(_url(wl, item, "reserve"), data={"name": "Mom"})
    c = _owner_client(app, db, user)
    for r in (c.get(f"/p/{wl.id}"), c.get(_url(wl, item))):
        assert r.status_code == 302 and r.headers["Location"].endswith(f"/lists/{wl.id}")
    r = c.post(_url(wl, item, "cancel"))
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/lists/{wl.id}")
    assert db.query(Reservation).count() == 1
    db.query(Reservation).delete()
    db.commit()
    r = c.post(_url(wl, item, "reserve"), data={"name": "x"})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/lists/{wl.id}")
    assert db.query(Reservation).count() == 0
    guest.post(_url(wl, item, "reserve"), data={"name": "Mom"})
    html = c.get("/all").text
    assert "Birthday" in html
    assert "reserved" not in html.lower() and "Mom" not in html


def test_robots_noindex(app, client, item_in_list):
    _, wl = item_in_list
    for path in ("/", "/all", "/nope", f"/p/{wl.id}", "/healthz"):
        assert client.get(path).headers["X-Robots-Tag"] == "noindex, nofollow", path
    assert '<meta name="robots" content="noindex, nofollow">' in client.get("/").text


def test_lang_switch_on_public_post_returns_to_list(app, db, item_in_list):
    item, wl = item_in_list
    _public(db, wl)
    c = app.test_client()
    c.get(f"/p/{wl.id}")
    r = c.post(_url(wl, item, "reserve"), data={"name": "  "})
    assert r.status_code == 400 and "Please enter your name." in r.text
    assert f'name="next" value="/p/{wl.id}"' in r.text
    assert db.query(Reservation).count() == 0


def test_brand_links_home_for_everyone(client):
    assert '<a class="brand" href="/">' in client.get("/all").text
