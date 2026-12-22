import os
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.calendar import today
from app.db import get_session


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url or not (make_url(url).database or "").endswith("_test"):
        pytest.fail("Нужна переменная TEST_DATABASE_URL с отдельной базой *_test")
    engine = create_engine(url)
    yield engine
    engine.dispose()


@pytest.fixture
def connection(engine):
    # Даже commit внутри обработчика завершает только SAVEPOINT.
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            yield conn
        finally:
            transaction.rollback()


@pytest.fixture
def client(connection, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    from app.main import app

    def session():
        with Session(
            connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as db:
            yield db

    app.dependency_overrides[get_session] = session
    app.dependency_overrides[today] = lambda: date(2026, 12, 22)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
