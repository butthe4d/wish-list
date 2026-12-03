"""Public lists: the directory of everyone's public lists and the `/p/<id>` guest view.

Same guest view, reserving and owner redirect as share links; the access rule is only
that the list is public, so making it private closes these addresses at once."""
from flask import Blueprint, abort, redirect, render_template, url_for

from .. import catalog
from ..db import get_session
from ..models import Wishlist
from .shared import (
    _is_owner, _render_grid, _render_item, _shared_item, handle_cancel, handle_reserve,
)

bp = Blueprint("public", __name__)


def _public_list(wl_id: int) -> Wishlist:
    wl = get_session().get(Wishlist, wl_id)
    if wl is None or not wl.is_public:
        abort(404)
    return wl


def render_directory() -> str:
    people = [
        (owner.name.split()[0], [(wl, catalog.live_item_count(wl)) for wl in lists])
        for owner, lists in catalog.public_directory(get_session())
    ]
    return render_template("directory.html", people=people)


@bp.get("/all")
def directory():
    return render_directory()


@bp.get("/p/<int:wl_id>")
def view(wl_id):
    wl = _public_list(wl_id)
    if _is_owner(wl):
        return redirect(url_for("member.list_view", wl_id=wl.id))
    return _render_grid(wl, "public")


@bp.get("/p/<int:wl_id>/items/<int:item_id>")
def item(wl_id, item_id):
    wl = _public_list(wl_id)
    if _is_owner(wl):
        return redirect(url_for("member.list_view", wl_id=wl.id))
    return _render_item(wl, _shared_item(wl, item_id), "public")


@bp.post("/p/<int:wl_id>/items/<int:item_id>/reserve")
def reserve(wl_id, item_id):
    wl = _public_list(wl_id)
    if _is_owner(wl):
        return redirect(url_for("member.list_view", wl_id=wl.id))
    return handle_reserve(wl, _shared_item(wl, item_id), "public")


@bp.post("/p/<int:wl_id>/items/<int:item_id>/cancel")
def cancel(wl_id, item_id):
    wl = _public_list(wl_id)
    if _is_owner(wl):
        return redirect(url_for("member.list_view", wl_id=wl.id))
    return handle_cancel(wl, _shared_item(wl, item_id), "public")
