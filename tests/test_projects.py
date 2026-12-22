import pytest


@pytest.mark.parametrize(
    "color",
    [
        "purple",
        "indigo",
        "blue",
        "sky",
        "cyan",
        "teal",
        "green",
        "lime",
        "yellow",
        "orange",
        "coral",
        "red",
        "pink",
        "magenta",
        "brown",
        "slate",
    ],
)
def test_project_palette(client, color):
    project = {"name": "Работа", "color": color}
    result = client.post("/api/projects", json=project)
    assert result.status_code == 201
    assert project.items() <= result.json().items()


def test_edit_project_and_keep_tasks_on_delete(client):
    project = client.post("/api/projects", json={"name": "Проект"}).json()
    key = project["id"]
    url = f"/api/projects/{key}"
    tasks = []
    for status in ("todo", "doing", "done"):
        item = client.post(
            "/api/tasks",
            json={"title": status, "status": status, "project_id": key, "due_date": "2026-12-20"},
        )
        tasks.append(item.headers["Location"])
    client.patch(tasks[1], json={"archived": True})
    assert client.patch(url, json={"color": "coral"}).json() == dict(project, color="coral")
    renamed = client.patch(url, json={"name": "  Важное  "}).json()
    assert renamed == dict(project, name="Важное", color="coral")
    for item in tasks:
        assert client.get(item).json()["project"] == renamed
    before = client.get("/api/tasks?scope=all").json()["items"]
    assert client.delete(url).status_code == 204
    assert client.get("/api/projects").json()["total"] == 0
    assert client.get("/api/tasks?scope=all").json()["items"] == [
        dict(row, project_id=None, project=None) for row in before
    ]
    assert client.get("/api/tasks?scope=archive").json()["total"] == 1
    assert client.delete(url).status_code == 404
    assert client.patch(url, json={"color": "lime"}).status_code == 404


def test_reject_invalid_project_edit(client):
    first = client.post("/api/projects", json={"name": "Книга"}).json()
    client.post("/api/projects", json={"name": "Заметки"})
    url = f"/api/projects/{first['id']}"
    for payload in (
        {},
        {"color": "unknown"},
        {"color": None},
        {"name": None},
        {"name": "  "},
        {"id": 1},
    ):
        assert client.patch(url, json=payload).status_code == 422
    assert client.patch(url, json={"name": "Заметки", "color": "red"}).status_code == 409
    assert client.get("/api/projects").json()["items"][0] == first
