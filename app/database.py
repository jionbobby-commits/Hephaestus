import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.db_gate import database_gate
from app.db_lock import database_file_lock, sqlite_database_path

DATABASE_URL = os.getenv("HEPHAESTUS_DATABASE_URL", "sqlite:///./data/hephaestus.db")
# Resolve once at import so the lock key is stable even if a caller later
# changes the working directory. None for in-memory/non-SQLite URLs.
DATABASE_FILE = sqlite_database_path(DATABASE_URL)

if DATABASE_URL.startswith("sqlite:///") and DATABASE_URL != "sqlite:///:memory:":
    database_path = DATABASE_URL.removeprefix("sqlite:///")
    if not database_path.startswith("/"):
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    # Hold the read side for the whole request so a restore cannot replace the
    # file while a request still has an open connection.
    # Lock order everywhere is process gate -> cross-process file lock.
    # Restore takes the write gate first and then the exclusive file lock, the
    # same order, so a waiting request cannot deadlock a restore that already
    # holds the gate.
    with database_gate.read():
        with database_file_lock(DATABASE_FILE, shared=True):
            db = SessionLocal()
            try:
                yield db
            finally:
                db.close()


def create_db() -> None:
    # Import models so SQLAlchemy registers every table before create_all.
    from app import models  # noqa: F401

    with database_file_lock(DATABASE_FILE, shared=True):
        Base.metadata.create_all(bind=engine)
