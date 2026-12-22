from datetime import UTC, datetime, timedelta

import pytest

from app.calendar import utc_now


@pytest.fixture
def clock(client):
    current = datetime(2026, 1, 1, 13, 30, tzinfo=UTC)
    client.app.dependency_overrides[utc_now] = lambda: current

    def advance(**delta):
        nonlocal current
        current += timedelta(**delta)

    return advance


def test_archive_boundary_and_restore(client, clock):
    url = client.post("/api/tasks", json={"title": "Книга", "status": "done"}).headers["Location"]
    clock(hours=23, minutes=59, seconds=59)
    initial = client.get(url).json()
    assert client.get("/api/stats").json()["next_archive_in"] == 1
    assert (
        client.patch(url, json={"status": "done", "title": "Роман"}).json()["archive_at"]
        == initial["archive_at"]
    )
    assert client.get("/api/tasks?scope=archive").json()["total"] == 0
    clock(seconds=1)
    assert client.get("/api/tasks").json()["total"] == 0
    stats = client.get("/api/stats").json()
    assert (stats["total"], stats["done"], stats["archived"], stats["next_archive_in"]) == (
        0,
        0,
        1,
        None,
    )
    assert client.get("/api/tasks?scope=archive&q=роман").json()["items"][0]["id"] == initial["id"]
    assert client.get("/api/tasks?scope=all").json()["total"] == 1
    restored = client.patch(url, json={"status": "todo"}).json()
    assert restored["completed_at"] is restored["archive_at"] is None
    clock(days=2)
    assert client.get("/api/tasks").json()["total"] == 1
    client.patch(url, json={"status": "done"})
    assert client.get("/api/stats").json()["next_archive_in"] == 86400


def test_settings_and_pending_tasks(client, clock):
    assert client.get("/api/settings").json() == {"theme": "light", "archive_days": 1}
    url = client.post("/api/tasks", json={"title": "Тест"}).headers["Location"]
    clock(days=2)
    client.patch(url, json={"status": "done"})
    clock(hours=12)
    settings = {"theme": "dark", "archive_days": 3}
    assert client.put("/api/settings", json=settings).json() == settings
    assert client.get("/api/settings").json() == settings
    assert client.get("/api/stats").json()["next_archive_in"] == 60 * 3600
    clock(days=1)
    assert client.get("/api/tasks").json()["total"] == 1
    client.put("/api/settings", json=dict(settings, archive_days=1))
    assert client.get("/api/tasks?scope=archive").json()["total"] == 1
    client.put("/api/settings", json=dict(settings, archive_days=7))
    assert client.get("/api/tasks?scope=archive").json()["total"] == 1
    assert client.delete(url).status_code == 204


@pytest.mark.parametrize("days", [0, -1, 366, 1.5, True, None])
def test_bad_archive_setting(client, days):
    assert (
        client.put("/api/settings", json={"theme": "dark", "archive_days": days}).status_code == 422
    )
    assert client.get("/api/settings").json() == {"theme": "light", "archive_days": 1}


def test_bad_theme(client):
    assert client.put("/api/settings", json={"theme": "pink", "archive_days": 1}).status_code == 422
    assert client.get("/api/tasks?scope=other").status_code == 422
