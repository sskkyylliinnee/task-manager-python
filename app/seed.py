"""Демонстрационные задачи со сроками относительно дня запуска."""

import json
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calendar import today, utc_now
from app.db import get_engine
from app.models import Preferences, Project, Status, Task
from app.schemas import ProjectCreate, TaskCreate

DEMO = Path(__file__).with_name("demo.json")


def seed(db: Session, day: date, source: Path = DEMO) -> int:
    with source.open(encoding="utf-8") as file:
        rows = json.load(file)

    projects = {p.name: p for p in db.scalars(select(Project))}
    titles = {r["title"] for r in rows}
    existing = set(
        db.execute(select(Task.title, Task.project_id).where(Task.title.in_(titles))).tuples()
    )
    days = db.get(Preferences, 1, with_for_update={"read": True}).archive_delay
    added = 0
    for row in rows:
        name = row.pop("project")
        meta = ProjectCreate(name=name, color=row.pop("color"))
        if name not in projects:
            projects[name] = Project(**meta.model_dump())
            db.add(projects[name])
            db.flush()
        project_id = projects[name].id
        key = (row["title"], project_id)
        if key in existing:
            continue
        due = day + timedelta(days=row.pop("days"))
        data = TaskCreate(**row, due_date=due, project_id=project_id)
        task = Task(**data.model_dump())
        if task.status == Status.DONE:
            task.complete(utc_now(), days)
        db.add(task)
        existing.add(key)
        added += 1
    return added


def main() -> None:
    with Session(get_engine()) as db, db.begin():
        added = seed(db, today())
    print(f"Добавлено задач: {added}")


if __name__ == "__main__":
    main()
