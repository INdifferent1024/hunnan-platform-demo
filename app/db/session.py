from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BASE_DIR, settings


def _normalize_database_url(url: str) -> str:
    """把 .env 里常见的 sqlite:///./data/platform.db 固定到项目根，避免受启动目录影响。"""
    prefix = "sqlite:///"
    if not url.startswith(prefix) or url == "sqlite:///:memory:":
        return url
    raw_path = url[len(prefix) :]
    if not raw_path or Path(raw_path).is_absolute():
        return url
    return prefix + (BASE_DIR / raw_path).as_posix()


DATABASE_URL = _normalize_database_url(settings.DATABASE_URL)

connect_args: dict = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    DATABASE_URL,
    echo=settings.DB_ECHO,
    pool_pre_ping=True,
    connect_args=connect_args,
    future=True,
)

if DATABASE_URL.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app.db.base import Base
    import app.models  # noqa: F401  确保所有模型注册到 Base.metadata

    Base.metadata.create_all(bind=engine)
    _ensure_compatible_columns()


def _ensure_compatible_columns() -> None:
    """SQLite 原型库的轻量迁移：create_all 不会给已有表补列。"""
    if not DATABASE_URL.startswith("sqlite"):
        return
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "enterprises" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("enterprises")}
    additions = {
        "discipline_codes": "ALTER TABLE enterprises ADD COLUMN discipline_codes JSON NOT NULL DEFAULT '[]'",
        "main_products": "ALTER TABLE enterprises ADD COLUMN main_products VARCHAR(300) NOT NULL DEFAULT ''",
        "tech_directions": "ALTER TABLE enterprises ADD COLUMN tech_directions VARCHAR(500) NOT NULL DEFAULT ''",
    }
    with engine.begin() as connection:
        for name, ddl in additions.items():
            if name not in columns:
                connection.execute(text(ddl))
