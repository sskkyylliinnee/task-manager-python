from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import __version__
from app.initialize import initialize
from app.models import Preferences, Project, Status, Task


def test_new_board_has_only_one_completed_task(connection):
    connection.exec_driver_sql("CREATE SCHEMA new_board")
    connection.exec_driver_sql("SET LOCAL search_path TO new_board")
    initialize(connection)
    initialize(connection)
    with Session(connection) as db:
        assert db.scalar(select(Project.id)) is None
        assert db.get(Preferences, 1).seen_version == __version__
        task = db.scalars(select(Task)).one()
        assert task.title == "Скачать Планер"
        assert task.description == "https://github.com/sskkyylliinnee/task-manager-python"
        assert task.status == Status.DONE
        assert task.project_id is None and task.due_date is None
        assert task.archive_at - task.completed_at == timedelta(days=1)

    connection.execute(delete(Task))
    initialize(connection)
    assert connection.scalar(select(Task.id)) is None


def test_upgrade_preserves_existing_board(connection):
    initialize(connection)
    assert connection.scalar(select(Task.id)) is None
    connection.execute(Task.__table__.insert().values(title="Моя задача"))
    initialize(connection)
    assert connection.scalars(select(Task.title)).all() == ["Моя задача"]
