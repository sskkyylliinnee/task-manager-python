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
    assert client.get("/api/settings").json() == {
        "theme": "light",
        "archive_days": 1,
        "auto_archive": True,
        "check_updates": True,
    }
    url = client.post("/api/tasks", json={"title": "Тест"}).headers["Location"]
    clock(days=2)
    client.patch(url, json={"status": "done"})
    clock(hours=12)
    settings = {"theme": "dark", "archive_days": 3, "auto_archive": True, "check_updates": True}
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
    assert client.get("/api/settings").json() == {
        "theme": "light",
        "archive_days": 1,
        "auto_archive": True,
        "check_updates": True,
    }


def test_bad_theme(client):
    assert client.put("/api/settings", json={"theme": "pink", "archive_days": 1}).status_code == 422
    assert client.get("/api/tasks?scope=other").status_code == 422


def test_disable_auto_archive_and_restart_countdown(client, clock):
    task = {"title": "Сделано", "status": "done"}
    archived = client.post("/api/tasks", json=task).headers["Location"]
    clock(days=2)
    active = client.post("/api/tasks", json=task).headers["Location"]
    clock(hours=5)
    settings = {"theme": "dark", "archive_days": 1, "auto_archive": False, "check_updates": True}
    assert client.put("/api/settings", json=settings).json() == settings
    assert client.get(active).json()["archive_at"] is None
    assert client.get(archived).json()["archived"]
    new = client.post("/api/tasks", json=task).json()
    assert new["archive_at"] is None and new["completed_at"]
    clock(days=400)
    assert not client.put("/api/settings", json={"theme": "light", "archive_days": 3}).json()[
        "auto_archive"
    ]
    stats = client.get("/api/stats").json()
    assert stats["total"] == stats["done"] == 2
    assert stats["next_archive_in"] is None and stats["archived"] == 1
    client.put("/api/settings", json=dict(settings, auto_archive=True, archive_days=3))
    assert client.get("/api/stats").json()["next_archive_in"] == 3 * 86400
    clock(hours=2)
    client.put("/api/settings", json=dict(settings, auto_archive=True))
    assert client.get("/api/stats").json()["next_archive_in"] == 22 * 3600
    clock(hours=22)
    assert client.get("/api/stats").json()["archived"] == 3


@pytest.mark.parametrize("status", ["todo", "doing", "done"])
def test_manual_only(client, clock, status):
    prefs = {"theme": "light", "auto_archive": False, "archive_days": 2, "check_updates": True}
    client.put("/api/settings", json=prefs)
    url = client.post("/api/tasks", json={"title": "Задача", "status": status}).headers["Location"]
    assert client.patch(url, json={"archived": True}).json()["archived"]
    clock(days=30)
    task = client.patch(url, json={"archived": False}).json()
    assert task["status"] == status and task["archive_at"] is None
    clock(days=30)
    assert not client.get(url).json()["archived"]
    assert client.get("/api/settings").json() == prefs
    assert client.put("/api/settings", json=dict(prefs, auto_archive="false")).status_code == 422


@pytest.mark.parametrize("status", ["todo", "doing", "done"])
@pytest.mark.parametrize("due,day", [("overdue", "2026-12-21"), ("today", "2026-12-22")])
def test_manual_archive_round_trip(client, clock, status, due, day):
    task = {"title": "Презентация", "status": status, "due_date": day}
    response = client.post("/api/tasks", json=task)
    url = response.headers["Location"]
    original = response.json()
    assert not original["archived"]
    archived = client.patch(url, json={"archived": True}).json()
    assert archived["archived"] and not archived["overdue"]
    assert archived["status"] == status
    assert archived["completed_at"] == original["completed_at"]
    assert client.get("/api/tasks?scope=archive&status=" + status).json()["items"] == [archived]
    assert client.get("/api/tasks?due=" + due).json()["total"] == 0
    stats = client.get("/api/stats").json()
    assert stats["archived"] == 1
    assert stats["total"] == stats["due_today"] == stats["overdue"] == stats["done"] == 0
    clock(days=3)
    assert client.patch(url, json={"archived": True}).json() == archived
    restored = client.patch(url, json={"archived": False}).json()
    assert restored["status"] == status and not restored["archived"]
    assert restored["due_date"] == day
    assert restored["completed_at"] == original["completed_at"]
    assert restored["overdue"] == original["overdue"]
    assert client.get("/api/tasks").json()["items"] == [restored]
    clock(hours=2)
    assert client.patch(url, json={"archived": False}).json() == restored
    if status == "done":
        assert client.get("/api/stats").json()["next_archive_in"] == 22 * 3600
    else:
        assert restored["archive_at"] is None
        assert client.get("/api/tasks?due=" + due).json()["total"] == 1


def test_restore_auto_archived_keeps_completion_and_restarts_timer(client, clock):
    response = client.post("/api/tasks", json={"title": "Письмо", "status": "done"})
    url = response.headers["Location"]
    clock(days=7)
    assert client.get(url).json()["archived"]
    restored = client.patch(url, json={"archived": False}).json()
    assert restored["status"] == "done" and not restored["archived"]
    assert restored["completed_at"] == response.json()["completed_at"]
    clock(hours=1)
    client.put("/api/settings", json={"theme": "dark", "archive_days": 2})
    assert client.get("/api/stats").json()["next_archive_in"] == 47 * 3600
    clock(hours=47)
    assert client.get(url).json()["archived"]


def test_save_fields_and_archive_together(client, clock):
    url = client.post("/api/tasks", json={"title": "Книга"}).headers["Location"]
    change = {"title": "Роман", "status": "doing", "archived": True}
    saved = client.patch(url, json=change).json()
    assert change.items() <= saved.items()
    assert client.patch(url, json={"description": "Заметка"}).json()["archived"]
    assert client.patch(url, json={"archived": "false"}).status_code == 422
    assert client.patch(url, json={"archived": None}).status_code == 422
