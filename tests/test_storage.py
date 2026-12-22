import json
from datetime import date
from unittest.mock import Mock

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.export import atomic_write, fetch_tasks
from app.models import Project, Task
from app.seed import DEMO, seed


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO tasks(title) VALUES (' ')",
        "INSERT INTO tasks(title) VALUES (NULL)",
        "INSERT INTO tasks(title,status) VALUES ('x','error')",
        "INSERT INTO tasks(title,priority) VALUES ('x','error')",
        "INSERT INTO tasks(title,project_id) VALUES ('x', -1)",
        "INSERT INTO projects(name,color) VALUES ('x','unknown')",
        "INSERT INTO projects(name,color) VALUES ('x','blue'),('x','green')",
    ],
)
def test_constraints(connection, sql):
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(text(sql))


def test_seed_is_repeatable(connection):
    with Session(connection, join_transaction_mode="create_savepoint") as db, db.begin():
        assert seed(db, date.today()) == 10
        assert seed(db, date.today()) == 0
        assert len(db.scalars(select(Task)).all()) == 10


def test_failed_seed_rolls_back(connection, tmp_path):
    data = json.loads(DEMO.read_text(encoding="utf-8"))
    data[-1]["priority"] = "invalid"
    path = tmp_path / "broken.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with (
        pytest.raises(ValueError),
        Session(connection, join_transaction_mode="create_savepoint") as db,
        db.begin(),
    ):
        seed(db, date.today(), path)
    assert connection.scalar(select(Project.id)) is None
    assert connection.scalar(select(Task.id)) is None


def test_atomic_file(tmp_path):
    path = tmp_path / "backup.json"
    with atomic_write(path) as output:
        output.write("[]")
    with pytest.raises(OSError), atomic_write(path) as output:
        output.write("[")
        raise OSError("Сбой записи")
    assert path.read_text() == "[]"
    assert list(tmp_path.iterdir()) == [path]


def test_export_pagination():
    client = Mock()
    client.get.return_value.json.side_effect = [
        dict(total=2, items=[{"title": "А"}]),
        dict(total=2, items=[{"title": "Б"}]),
    ]
    assert len(fetch_tasks(client, "http://localhost")) == 2
    assert client.get.call_args.kwargs["params"]["offset"] == 1
    assert client.get.return_value.raise_for_status.call_count == 2
