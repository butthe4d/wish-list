from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config as AlembicConfig
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text

from wishlist.db import MIGRATIONS_DIR, Base, upgrade_db


def test_existing_lists_become_private(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.attributes["database_url"] = url
    command.upgrade(cfg, "0002")

    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(text(
            "INSERT INTO user (id, name, email, language, is_admin, key_hash, key_version, created_at) "
            "VALUES (1, 'Ania', 'a@x.pl', 'en', 0, :h, 1, '2026-01-01')"), {"h": "0" * 64})
        c.execute(text(
            "INSERT INTO wishlist (id, owner_id, name, share_version, theme, created_at, updated_at) "
            "VALUES (1, 1, 'L', 1, 'classic', '2026-01-01', '2026-01-01')"))

    upgrade_db(url)

    with engine.connect() as c:
        assert c.execute(text("SELECT name, is_public FROM wishlist")).one() == ("L", 0)
        diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
    assert diff == []
    engine.dispose()
