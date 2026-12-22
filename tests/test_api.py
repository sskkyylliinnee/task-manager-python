import pytest
from sqlalchemy import event


def test_crud(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert "Планер" in client.get("/").text
    created = client.post("/api/tasks", json={"title": "  Первая  "})
    assert created.status_code == 201
    url = created.headers["Location"]
    assert created.json()["status"] == "todo"
    assert client.get(url).json()["title"] == "Первая"
    fields = dict(
        title="Другая",
        description="Новый текст",
        status="doing",
        priority="high",
        due_date="2026-12-21",
    )
    assert client.patch(url, json=fields).status_code == 200
    data = client.get(url).json()
    assert fields.items() <= data.items()
    assert data["overdue"]
    assert not client.patch(url, json={"status": "done"}).json()["overdue"]
    assert client.patch(url, json={"status": "todo"}).json()["overdue"]
    assert client.patch(url, json={"due_date": None}).json()["due_date"] is None
    response = client.delete(url)
    assert response.status_code == 204 and not response.content
    assert client.get(url).status_code == 404
    assert client.delete(url).status_code == 404
    assert client.patch(url, json={"title": "x"}).status_code == 404


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"title": "  "},
        {"title": "x" * 161},
        {"priority": "urgent"},
        {"status": "other"},
        {"due_date": "2026-02-29"},
        {"project_id": 9999},
        {"description": None},
        {"id": 1},
        {"title": None},
    ],
)
def test_bad_patch_is_atomic(client, data):
    url = client.post("/api/tasks", json={"title": "Старая"}).headers["Location"]
    assert client.patch(url, json=data).status_code == 422
    assert client.get(url).json()["title"] == "Старая"


@pytest.mark.parametrize("query", ["limit=101", "offset=-1", "limit=0", "status=bad", "due=later"])
def test_query_validation(client, query):
    assert client.get(f"/api/tasks?{query}").status_code == 422


def test_dates_and_statistics(client):
    for day, status in [(21, "done"), (21, "todo"), (22, "doing"), (22, "done"), (23, "todo")]:
        result = client.post(
            "/api/tasks", json={"title": "Дело", "due_date": f"2026-12-{day}", "status": status}
        )
        assert result.status_code == 201
    stats = client.get("/api/stats").json()
    assert 0 < stats.pop("next_archive_in") <= 86400
    assert stats == dict(archived=0, today="2026-12-22", total=5, overdue=1, due_today=1, done=2)
    assert client.get("/api/tasks?due=overdue").json()["total"] == 1
    assert client.get("/api/tasks?due=today").json()["items"][0]["status"] == "doing"


def test_projects_search_and_query_count(client, connection):
    payload = {"name": "Работа", "color": "blue"}
    project = client.post("/api/projects", json=payload).json()
    assert client.post("/api/projects", json=payload).status_code == 409
    assert client.get("/api/projects?limit=1").json()["items"] == [project]
    for title in ("Ёжик", "Презентация", "Скидка 10%"):
        client.post("/api/tasks", json={"title": title, "project_id": project["id"]})
    assert client.get("/api/tasks", params={"q": "ёжИК"}).json()["total"] == 1
    assert client.get("/api/tasks", params={"q": "%"}).json()["total"] == 1
    query = dict(status="todo", priority="medium", project_id=project["id"])
    page = client.get("/api/tasks", params=dict(query, offset=1, limit=1)).json()
    assert page["total"] == 3 and page["items"][0]["title"] == "Презентация"
    selects = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)

    event.listen(connection, "before_cursor_execute", record)
    try:
        rows = client.get("/api/tasks", params=query).json()["items"]
    finally:
        event.remove(connection, "before_cursor_execute", record)
    assert len(rows) == 3 and all(row["project"] == project for row in rows)
    assert len(selects) == 2
    url = f"/api/tasks/{rows[0]['id']}"
    assert client.patch(url, json={"project_id": None}).json()["project"] is None
    assert client.get("/api/tasks", params=query).json()["total"] == 2
