"""SQLite engine for the app database (step S1).

File: data/app.db at the repo root (override with env RURALLOAD_DB, used by tests). Tables are created
on API startup if missing (`init_db`), so the data survives restarts and `--reload`: uvicorn only
watches *.py files, and the file lives outside the code.
"""
import os
from pathlib import Path

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from . import models  # noqa: F401  (registers the tables on SQLModel.metadata)

REPO = Path(__file__).resolve().parents[2]
DEFAULT_DB = REPO / "data" / "app.db"


def db_path() -> Path:
    return Path(os.getenv("RURALLOAD_DB", DEFAULT_DB))


def make_engine(path: Path | str | None = None):
    path = Path(path or db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")     # SQLite ignores foreign keys unless asked
        cur.execute("PRAGMA journal_mode=WAL")    # readers don't block the writer (API + seed script)
        cur.close()

    return engine


_ENGINE = None


def get_engine():
    global _ENGINE
    if _ENGINE is None or Path(_ENGINE.url.database) != db_path():
        _ENGINE = make_engine()
    return _ENGINE


def init_db(engine=None):
    """Create the file and any missing tables; existing data is never touched."""
    engine = engine or get_engine()
    SQLModel.metadata.create_all(engine)
    return engine


def session(engine=None) -> Session:
    return Session(engine or get_engine())
