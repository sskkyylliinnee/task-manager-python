from uuid import uuid4

import pytest

from app import __version__
from app.updates import HISTORY

URL = "/api/transfer"


def test_full_transfer_and_local_edits(client):
    project = client.post("/api/projects", json={"name": "Работа", "color": "red"}).json()
    task = dict(
        title="Книга",
        description="Текст\nс новой строки 📕",
        priority="high",
        due_date="2027-01-03",
        project_id=project["id"],
    )
    for status in ("todo", "doing", "done"):
        item = client.post("/api/tasks", json=dict(task, status=status))
        if status != "todo":
            client.patch(item.headers["location"], json={"archived": True})
    exported = client.get(URL)
    assert "attachment" in exported.headers["Content-Disposition"]
    rows = exported.json()
    assert len(rows) == 3
    for row in rows:
        client.delete(f"/api/tasks/{row['id']}")
    client.delete(f"/api/projects/{project['id']}")
    assert client.post(URL, json=rows).json() == {"added": 3, "skipped": 0, "projects": 1}
    after = client.get(URL).json()
    for before, current in zip(rows, after, strict=True):
        assert current["id"] != before["id"]
        assert current["project_id"] != project["id"]
        assert current["project"]["name"] == "Работа"
        assert current["project"]["color"] == "red"
        for field in (
            "title",
            "description",
            "priority",
            "due_date",
            "created_at",
            "status",
            "archived",
            "completed_at",
            "archive_at",
            "transfer_id",
        ):
            assert current[field] == before[field]
    client.patch(f"/api/tasks/{after[0]['id']}", json={"title": "Моя правка"})
    assert client.post(URL, json=rows).json() == {"added": 0, "skipped": 3, "projects": 0}
    assert client.get(URL).json()[0]["title"] == "Моя правка"


def test_merge_project_and_disabled_auto_archive(client):
    p = client.post("/api/projects", json={"name": "Учёба", "color": "lime"}).json()
    client.post("/api/tasks", json={"title": "Домой", "status": "done", "project_id": p["id"]})
    row = client.get(URL).json()[0]
    row["project"]["color"] = "sky"
    row["transfer_id"] = str(uuid4())
    client.put("/api/settings", json={"theme": "dark", "archive_days": 2, "auto_archive": False})
    assert client.post(URL, json=[row, row]).json() == {"added": 1, "skipped": 1, "projects": 0}
    imported = client.get(URL).json()[1]
    assert imported["project"] == p and imported["archive_at"] is None
    assert imported["completed_at"] == row["completed_at"]


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "  "},
        {"title": "x\0y"},
        {"project_id": 123},
        {"completed_at": "2020-03-03"},
        {"archived": True},
        {"transfer_id": None},
        {"status": "oops"},
        {"description": "x" * 3001},
        {"extra": 2},
    ],
)
def test_bad_row_rejects_whole_import(client, bad):
    row = client.post("/api/tasks", json={"title": "Тест"}).json()
    row["transfer_id"] = str(uuid4())
    assert client.post(URL, json=[row, dict(row, **bad)]).status_code == 422
    assert len(client.get(URL).json()) == 1


def test_old_export_and_large_board(client):
    row = client.post("/api/tasks", json={"title": "Тест"}).json()
    client.delete(f"/api/tasks/{row['id']}")
    del row["transfer_id"], row["restored_at"]
    rows = [dict(row, id=i + 1) for i in range(120)]
    assert client.post(URL, json=rows).json()["added"] == 120
    assert client.post(URL, json=rows).json()["skipped"] == 120
    assert len(client.get(URL).json()) == 120


def test_update_preferences_and_history(client):
    assert HISTORY[0][0] == __version__
    history = client.get("/api/updates").json()
    assert history["unseen"] == 1 and history["version"] == __version__
    assert history["entries"][1]["version"] == "0.2"
    assert client.post("/api/updates/seen").status_code == 204
    assert client.get("/api/updates").json()["unseen"] == 0
    settings = client.get("/api/settings").json()
    assert settings["check_updates"]
    settings["check_updates"] = False
    assert client.put("/api/settings", json=settings).json() == settings
    assert not client.put("/api/settings", json=dict(theme="dark", archive_days=2)).json()[
        "check_updates"
    ]
    assert (
        client.put("/api/settings", json=dict(settings, check_updates="false")).status_code == 422
    )
    assert client.get("/api/updates").json()["unseen"] == 0
