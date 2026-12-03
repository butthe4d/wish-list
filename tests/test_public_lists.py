from conftest import make_user

from wishlist import catalog, sharing
from wishlist.models import Item, Wishlist
from wishlist.reservations import reserve


def test_new_list_is_private_by_default(db, user):
    wl = catalog.create_wishlist(db, user, name="L", description=None)
    assert db.get(Wishlist, wl.id).is_public is False


def test_update_sets_and_keeps_visibility(db, user):
    wl = catalog.create_wishlist(db, user, name="L", description=None)
    catalog.update_wishlist(db, wl, name="L", description=None, theme="classic", is_public=True)
    db.expire_all()
    assert db.get(Wishlist, wl.id).is_public is True
    catalog.update_wishlist(db, wl, name="L2", description=None, theme="classic")
    db.expire_all()
    assert db.get(Wishlist, wl.id).is_public is True


def test_public_directory_groups_sorts_and_hides(db):
    bob = make_user(db, "Bob Y", "b@example.com")[0]
    adam = make_user(db, "adam X", "a@example.com")[0]
    hidden = make_user(db, "Cara Nowak", "c@example.com")[0]
    catalog.create_wishlist(db, adam, name="B", description=None, is_public=True)
    catalog.create_wishlist(db, adam, name="a", description=None, is_public=True)
    catalog.create_wishlist(db, adam, name="C", description=None)
    catalog.create_wishlist(db, hidden, name="Hidden", description=None)
    catalog.create_wishlist(db, bob, name="Empty", description=None, is_public=True)

    result = catalog.public_directory(db)
    assert [(u.name, [w.name for w in lists]) for u, lists in result] == [
        ("adam X", ["a", "B"]),
        ("Bob Y", ["Empty"]),
    ]


def test_live_item_count_ignores_deleted(db, user, catalog_mailer):
    wl = catalog.create_wishlist(db, user, name="L", description=None)
    a = catalog.create_item(db, user, name="A", description=None, link=None)
    b = catalog.create_item(db, user, name="B", description=None, link=None)
    catalog.add_items_to_wishlist(db, wl, [a.id, b.id])
    assert catalog.live_item_count(wl) == 2
    reserve(db, b, wl, reserver_name="Bob", guest_token="t")
    catalog.delete_item(db, b)
    db.refresh(wl)
    assert db.get(Item, b.id).deleted_at is not None
    assert catalog.live_item_count(wl) == 1


def test_public_link_uses_base_url(app, db, user):
    wl = catalog.create_wishlist(db, user, name="L", description=None)
    with app.test_request_context():
        assert sharing.public_link(wl) == f"https://wish.example/p/{wl.id}"
