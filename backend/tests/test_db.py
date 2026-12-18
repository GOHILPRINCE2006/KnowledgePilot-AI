from pathlib import Path
from unittest.mock import patch

import pytest
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import MetaData, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

import app.core.config as config_module
from app.core.config import get_settings, normalize_database_url
from app.db.base import Base
from app.db.session import get_db, get_engine, get_session_factory

_DUMMY_SUPABASE_URL = (
    "postgresql+psycopg://postgres.example:testpass"
    "@aws-0-example.pooler.supabase.com:5432/postgres?sslmode=require"
)


def _clear_db_caches() -> None:
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()


def test_settings_loads_and_normalizes_supabase_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_db_caches()
    raw_url = (
        "postgresql://postgres.example:test%40pass"
        "@aws-0-example.pooler.supabase.com:5432/postgres"
    )
    monkeypatch.setenv("DATABASE_URL", raw_url)

    settings = get_settings()
    parsed = make_url(settings.database_url)
    assert parsed.drivername == "postgresql+psycopg"
    assert parsed.password == "test@pass"
    assert parsed.query.get("sslmode") == "require"
    assert "test@pass" not in repr(settings)
    assert "test%40pass" not in repr(settings)
    _clear_db_caches()


def test_normalize_preserves_explicit_sslmode() -> None:
    explicit_url = (
        "postgresql+psycopg://postgres.example:testpass"
        "@aws-0-example.pooler.supabase.com:5432/postgres?sslmode=verify-full"
    )
    parsed = make_url(normalize_database_url(explicit_url))
    assert parsed.query.get("sslmode") == "verify-full"


def test_get_engine_requires_database_url(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_db_caches()
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(config_module, "ENV_FILE", tmp_path / ".env.missing")

    with pytest.raises(RuntimeError, match="DATABASE_URL is not configured"):
        get_engine()
    _clear_db_caches()


def test_engine_reused_and_session_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_db_caches()
    monkeypatch.setenv("DATABASE_URL", _DUMMY_SUPABASE_URL)

    engine_one = get_engine()
    engine_two = get_engine()
    assert engine_one is engine_two
    assert engine_one.dialect.name == "postgresql"
    assert engine_one.dialect.driver == "psycopg"
    assert isinstance(Base.metadata, MetaData)

    db_gen = get_db()
    session = next(db_gen)
    assert isinstance(session, Session)
    assert session.bind is engine_one

    with patch.object(session, "close", wraps=session.close) as close_spy:
        with pytest.raises(StopIteration):
            next(db_gen)
        close_spy.assert_called_once()

    engine_one.dispose()
    _clear_db_caches()


def test_alembic_configuration_loads() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    script_dir = ScriptDirectory.from_config(alembic_cfg)
    assert Path(script_dir.dir).resolve() == (backend_dir / "migrations").resolve()


def test_supabase_live_connection_session_and_alembic() -> None:
    _clear_db_caches()
    settings = get_settings()
    if not settings.database_url:
        pytest.skip("DATABASE_URL is not configured in backend/.env")

    parsed = make_url(settings.database_url)
    assert parsed.host not in {"localhost", "127.0.0.1", "::1"}
    assert parsed.query.get("sslmode") == "require"

    engine = get_engine()
    db_gen = get_db()
    session = next(db_gen)
    try:
        assert session.execute(text("SELECT 1")).scalar_one() == 1
        raw_conn = session.connection().connection.driver_connection
        assert raw_conn.pgconn.ssl_in_use is True

        migration_ctx = MigrationContext.configure(session.connection())
        assert migration_ctx.dialect.name == "postgresql"
    finally:
        with pytest.raises(StopIteration):
            next(db_gen)

    engine.dispose()
    _clear_db_caches()
