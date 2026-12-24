"""Подготовка доски при запуске Планера."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, inspect
from sqlalchemy.orm import Session

from app import __version__
from app.calendar import utc_now
from app.db import get_engine
from app.models import Preferences, Task

REPOSITORY_URL = "https://github.com/sskkyylliinnee/task-manager-python"


def initialize(connection: Connection) -> None:
    # Пустая доска после удаления задач тоже считается существующей.
    first_launch = not inspect(connection).has_table("tasks")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")
    if first_launch:
        with Session(connection) as db, db.begin():
            task = Task(title="Скачать Планер", description=REPOSITORY_URL)
            prefs = db.get(Preferences, 1)
            prefs.seen_version = __version__
            task.complete(utc_now(), prefs.archive_delay)
            db.add(task)


def main() -> None:
    # Схема и первая задача фиксируются вместе, в одной транзакции.
    with get_engine().begin() as connection:
        initialize(connection)


if __name__ == "__main__":
    main()
