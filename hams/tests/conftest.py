"""
Shared test setup. Every test gets a brand-new empty in-memory database,
so tests never touch your real readings.db and never affect each other.
"""
import os
import tempfile

# Must happen BEFORE the app is imported: the app's own engine (only used at
# start-up) points to a throw-away file, not to the real database.
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "unused.db").replace("\\", "/")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.websocket_manager import manager


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",  # in memory
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # one shared connection, so all threads see the same data
    )
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    manager.active.clear()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    manager.active.clear()
    engine.dispose()
