"""
database.py - connects the project to SQLite using SQLAlchemy.

  engine        = the connection to the database file
  SessionLocal  = a factory that creates "sessions" (a session is one
                  conversation with the database)
  Base          = the parent class of all our tables (see models.py)
  get_db()      = a FastAPI "dependency" that gives each request its own
                  session and always closes it afterwards
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


# check_same_thread=False: FastAPI may use the connection from different
# threads, and SQLite blocks that by default.
engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False},
)

SessionLocal = sessionmaker(bind=engine, autoflush=False)


def init_db() -> None:
    """Create the tables if they do not exist yet. Existing data is kept."""
    from . import models  # noqa: F401  (importing registers the tables)

    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
