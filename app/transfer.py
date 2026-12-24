"""Перенос задач между независимыми досками, включая старые выгрузки app.export."""

from datetime import UTC, date, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, HTTPException, Response
from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.calendar import Now, Today
from app.db import SessionDep
from app.initialize import REPOSITORY_URL
from app.models import Preferences, Priority, Project, Status, Task
from app.schemas import TaskOut

router = APIRouter(prefix="/api/transfer")


class IncomingTask(TaskOut):
    # Поля из файла обязательны, даже когда у TaskCreate есть значения по умолчанию.
    description: str = Field(max_length=3000)
    status: Status
    priority: Priority
    due_date: date | None
    project_id: int | None
    created_at: AwareDatetime
    completed_at: AwareDatetime | None
    restored_at: AwareDatetime | None = None
    archive_at: AwareDatetime | None
    archived: bool = Field(strict=True)
    transfer_id: UUID | None = None

    @model_validator(mode="after")
    def check_export(self):
        if self.transfer_id is None:
            if "transfer_id" in self.model_fields_set or "restored_at" in self.model_fields_set:
                raise ValueError("Повреждён идентификатор задачи")
            # До версии 0.2.1 идентификаторы были уникальны только внутри одной базы.
            stamp = self.created_at.astimezone(UTC).isoformat()
            self.transfer_id = uuid5(NAMESPACE_URL, f"{REPOSITORY_URL}/{self.id}/{stamp}")
        if self.project_id != (self.project.id if self.project else None):
            raise ValueError("Проверьте проект задачи")
        if "\0" in self.title + self.description + (self.project.name if self.project else ""):
            raise ValueError("В тексте есть недопустимый символ")
        if (self.status == Status.DONE) != (self.completed_at is not None):
            raise ValueError("Статус и дата выполнения не совпадают")
        if self.restored_at and (not self.completed_at or self.restored_at < self.completed_at):
            raise ValueError("Проверьте дату возврата из архива")
        if self.archived and self.archive_at is None:
            raise ValueError("Не указана дата архивации")
        if not self.archived and self.status != Status.DONE and self.archive_at:
            raise ValueError("Неожиданная дата архивации")
        start = self.restored_at or self.completed_at
        if start and self.archive_at and self.archive_at < start:
            raise ValueError("Дата архивации раньше выполнения задачи")
        return self


@router.get("")
def export_tasks(db: SessionDep, day: Today, now: Now, response: Response) -> list[TaskOut]:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Disposition"] = f'attachment; filename="planner-{day}.json"'
    query = select(Task).options(joinedload(Task.project)).order_by(Task.id)
    return [TaskOut.from_task(row, day, now) for row in db.scalars(query)]


@router.post("")
def import_tasks(items: list[IncomingTask], db: SessionDep, now: Now) -> dict[str, int]:
    if not items:
        return {"added": 0, "skipped": 0, "projects": 0}
    added = created = 0
    try:
        with db.begin():
            prefs = db.get(Preferences, 1, with_for_update=True)
            existing = set(db.scalars(select(Task.transfer_id)))
            projects = {p.name: p for p in db.scalars(select(Project))}
            welcome = db.scalar(
                select(Task.id)
                .filter_by(title="Скачать Планер", description=REPOSITORY_URL, status=Status.DONE)
                .limit(1)
            )
            for row in items:
                if row.transfer_id in existing:
                    continue
                if (
                    row.title == "Скачать Планер"
                    and row.description == REPOSITORY_URL
                    and row.status == Status.DONE
                ):
                    if welcome:
                        continue
                    welcome = True
                existing.add(row.transfer_id)
                project = None
                if row.project:
                    name = row.project.name
                    if name not in projects:
                        projects[name] = Project(name=name, color=row.project.color)
                        created += 1
                    project = projects[name]
                task = Task(
                    **row.model_dump(
                        exclude={"id", "project_id", "project", "archived", "overdue"}
                    ),
                    project=project,
                )
                if row.archived:
                    if row.archive_at > now:
                        raise HTTPException(
                            422, "Дата архивирования в будущем. Проверьте часы устройства."
                        )
                elif row.status == Status.DONE:
                    # При переносе доска остаётся в том же состоянии, срок задаёт новое устройство.
                    start = max(now, row.restored_at or row.completed_at)
                    task.archive_at = (
                        start + timedelta(days=prefs.archive_days) if prefs.auto_archive else None
                    )
                db.add(task)
                added += 1
    except (IntegrityError, OverflowError) as exc:
        raise HTTPException(
            422, "Не удалось импортировать файл. Проверьте проекты и даты."
        ) from exc
    return {"added": added, "skipped": len(items) - added, "projects": created}
