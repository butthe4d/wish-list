from __future__ import annotations

import re
import logging
from collections.abc import Iterable
from typing import TypeAlias
from urllib.parse import urlsplit

from flask import abort
from flask_babel import gettext as _
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from .config import get_base_url
from .errors import ValidationError
from .models import Item, User, Wishlist, utcnow
from .notify import get_mailer
from .themes import get_settings, validate_theme
from . import images, reservations
from .pictures import PictureError, download_image
from .reservations import notify_orphan, orphan_state

log = logging.getLogger(__name__)

# ("keep",) | ("none",) | ("temp", token) | ("url", image_url)
ImageChoice: TypeAlias = tuple[str, ...]

NAME_MAX = 200
WISHLIST_NAME_MAX = 100
WISHLIST_DESCRIPTION_MAX = 500
DESCRIPTION_MAX = 2000
LINK_MAX = 2000
# "scheme:" that is not "host:port"
_OPAQUE_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:(?!\d+(/|$))")



def _notify(s: Session, item: Item, was_orphaned: bool) -> None:
    notify_orphan(s, item, get_mailer(), was_orphaned=was_orphaned, base_url=get_base_url())

def normalize_link(raw: str | None) -> str | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    if "://" not in raw:
        if _OPAQUE_SCHEME.match(raw):  # "javascript:alert(1)", "mailto:x", ...
            raise ValidationError("link", _("The link must start with http:// or https://."))
        raw = "https://" + raw
    parts = urlsplit(raw)
    if parts.scheme.lower() not in ("http", "https"):
        raise ValidationError("link", _("The link must start with http:// or https://."))
    try:
        host = parts.hostname
    except ValueError:
        host = None
    if not host:
        raise ValidationError("link", _("The link is not a valid address."))
    if len(raw) > LINK_MAX:
        raise ValidationError("link", _("The link is too long."))
    return raw


def _clean_fields(name: str, description: str | None, link: str | None):
    name = (name or "").strip()
    if not name:
        raise ValidationError("name", _("Name is required."))
    if len(name) > NAME_MAX:
        raise ValidationError("name", _("Name is too long."))
    description = (description or "").strip() or None
    if description is not None and len(description) > DESCRIPTION_MAX:
        raise ValidationError("description", _("Description is too long."))
    return name, description, normalize_link(link)


def _remove_file(name: str | None) -> None:
    if not name:
        return
    try:
        images.delete(name)
    except OSError:
        log.warning("could not delete picture file %s", name, exc_info=True)


def set_item_image(s: Session, item: Item, choice: ImageChoice) -> None:
    kind = choice[0] if choice else None
    if kind == "keep":
        return
    if kind == "none":
        new = None
    elif kind == "temp" and len(choice) == 2:
        try:
            new = images.promote_temp(choice[1])
        except PictureError:
            raise ValidationError("image", _("Couldn't use that picture.")) from None
    elif kind == "url" and len(choice) == 2:
        try:
            new = images.store(download_image(choice[1]))
        except PictureError:
            raise ValidationError("image", _("Couldn't use that picture.")) from None
    else:
        raise ValueError(f"unknown image choice: {choice!r}")
    old = item.image
    item.image = new
    item.updated_at = utcnow()
    try:
        s.commit()
    except Exception:
        s.rollback()
        if new is not None:
            _remove_file(new)
        raise
    if old != new:
        _remove_file(old)


def set_item_wishlists(s: Session, item: Item, wishlist_ids: Iterable[int]) -> None:
    ids = set(wishlist_ids)
    lists = []
    if ids:
        lists = list(
            s.scalars(
                select(Wishlist).where(Wishlist.id.in_(ids), Wishlist.owner_id == item.owner_id)
            )
        )
        if len(lists) != len(ids):
            abort(404)
    item.wishlists = lists
    if lists:
        reservations.reset_dismissal(item)


def create_item(
    s: Session,
    owner: User,
    *,
    name: str,
    description: str | None,
    link: str | None,
    wishlist_ids: Iterable[int] = (),
) -> Item:
    name, description, link = _clean_fields(name, description, link)
    item = Item(owner_id=owner.id, name=name, description=description, link=link)
    s.add(item)
    s.flush()
    try:
        set_item_wishlists(s, item, wishlist_ids)
    except Exception:
        s.rollback()
        raise
    s.commit()
    return item


def update_item(
    s: Session,
    item: Item,
    *,
    name: str,
    description: str | None,
    link: str | None,
    wishlist_ids: Iterable[int] = (),
) -> Item:
    name, description, link = _clean_fields(name, description, link)
    was = orphan_state(s, item)
    set_item_wishlists(s, item, wishlist_ids)
    item.name, item.description, item.link = name, description, link
    item.updated_at = utcnow()
    s.commit()
    _notify(s, item, was)
    return item


def delete_item(s: Session, item: Item) -> None:
    was = orphan_state(s, item)
    if item.reservation is not None:
        item.deleted_at = utcnow()
        item.wishlists = []
        s.commit()
        _notify(s, item, was)
    else:
        image = item.image
        s.delete(item)
        s.commit()
        _remove_file(image)


def get_owned_item(s: Session, user: User, item_id: int) -> Item:
    item = s.get(Item, item_id)
    if item is None or item.owner_id != user.id or item.deleted_at is not None:
        abort(404)
    return item


def _clean_wishlist_fields(name: str, description: str | None):
    name = (name or "").strip()
    if not name:
        raise ValidationError("name", _("Name is required."))
    if len(name) > WISHLIST_NAME_MAX:
        raise ValidationError("name", _("Name is too long."))
    description = (description or "").strip() or None
    if description is not None and len(description) > WISHLIST_DESCRIPTION_MAX:
        raise ValidationError("description", _("Description is too long."))
    return name, description


def create_wishlist(
    s: Session, owner: User, *, name: str, description: str | None, theme: str | None = None,
    is_public: bool = False,
) -> Wishlist:
    name, description = _clean_wishlist_fields(name, description)
    theme = validate_theme(theme) if theme is not None else get_settings(s).default_theme
    wl = Wishlist(
        owner_id=owner.id, name=name, description=description, theme=theme, is_public=is_public
    )
    s.add(wl)
    s.commit()
    return wl


def update_wishlist(
    s: Session, wl: Wishlist, *, name: str, description: str | None, theme: str,
    is_public: bool | None = None,
) -> Wishlist:
    name, description = _clean_wishlist_fields(name, description)
    theme = validate_theme(theme)
    wl.name, wl.description, wl.theme = name, description, theme
    if is_public is not None:
        wl.is_public = is_public
    wl.updated_at = utcnow()
    s.commit()
    return wl


def live_item_count(wl: Wishlist) -> int:
    return sum(1 for item in wl.items if item.deleted_at is None)


def public_directory(s: Session) -> list[tuple[User, list[Wishlist]]]:
    """Owners with at least one public list, by name; each owner's public lists by name."""
    rows = s.scalars(
        select(Wishlist).where(Wishlist.is_public.is_(True)).options(joinedload(Wishlist.owner), selectinload(Wishlist.items))
    ).all()
    groups: dict[int, tuple[User, list[Wishlist]]] = {}
    for wl in rows:
        groups.setdefault(wl.owner_id, (wl.owner, []))[1].append(wl)
    result = sorted(groups.values(), key=lambda g: g[0].name.casefold())
    for _owner, lists in result:
        lists.sort(key=lambda w: w.name.casefold())
    return result


def delete_wishlist(s: Session, wl: Wishlist) -> None:
    items = list(wl.items)
    before = {item.id: orphan_state(s, item) for item in items}
    s.delete(wl)
    s.commit()
    for item in items:
        _notify(s, item, before[item.id])


def add_items_to_wishlist(s: Session, wl: Wishlist, item_ids: Iterable[int]) -> None:
    ids = set(item_ids)
    if not ids:
        return
    items = list(
        s.scalars(
            select(Item).where(
                Item.id.in_(ids), Item.owner_id == wl.owner_id, Item.deleted_at.is_(None)
            )
        )
    )
    if len(items) != len(ids):
        abort(404)
    present = {i.id for i in wl.items}
    wl.items.extend(i for i in items if i.id not in present)
    for i in items:
        reservations.reset_dismissal(i)
    s.commit()


def remove_item_from_wishlist(s: Session, wl: Wishlist, item: Item) -> None:
    was = orphan_state(s, item)
    if item in wl.items:
        wl.items.remove(item)
    s.commit()
    _notify(s, item, was)


def get_owned_wishlist(s: Session, user: User, wishlist_id: int) -> Wishlist:
    wl = s.get(Wishlist, wishlist_id)
    if wl is None or wl.owner_id != user.id:
        abort(404)
    return wl
