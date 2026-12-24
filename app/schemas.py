from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import Priority, Status, Task

Title = Annotated[str, Field(min_length=1, max_length=160)]
Description = Annotated[str, Field(max_length=3000)]
Id = Annotated[int, Field(gt=0, le=2147483647)]
Color = Literal[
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
]
ProjectName = Annotated[str, Field(min_length=1, max_length=48)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class BoardSettings(Input):
    model_config = ConfigDict(from_attributes=True)
    theme: Literal["light", "dark"]
    archive_days: int = Field(strict=True, ge=1, le=365)
    auto_archive: bool = Field(default=True, strict=True)
    check_updates: bool = Field(default=True, strict=True)


class ProjectCreate(Input):
    name: ProjectName
    color: Color = "purple"


class ProjectPatch(Input):
    name: ProjectName | None = None
    color: Color | None = None

    @model_validator(mode="after")
    def check_changes(self):
        if not self.model_fields_set:
            raise ValueError("Укажите хотя бы одно изменение")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Название и цвет не могут быть null")
        return self


class ProjectOut(ProjectCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class TaskCreate(Input):
    title: Title
    description: Description = ""
    status: Status = Status.TODO
    priority: Priority = Priority.MEDIUM
    due_date: date | None = None
    project_id: Id | None = None


class TaskPatch(Input):
    archived: bool | None = Field(default=None, strict=True)
    title: Title | None = None
    description: Description | None = None
    status: Status | None = None
    priority: Priority | None = None
    due_date: date | None = None
    project_id: Id | None = None

    @model_validator(mode="after")
    def check_changes(self):
        if not self.model_fields_set:
            raise ValueError("Укажите хотя бы одно изменение")
        for key in self.model_fields_set - {"due_date", "project_id"}:
            if getattr(self, key) is None:
                raise ValueError(f"Поле {key} не может быть null")
        return self


class TaskOut(TaskCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    transfer_id: UUID
    restored_at: datetime | None
    created_at: datetime
    completed_at: datetime | None
    archive_at: datetime | None
    project: ProjectOut | None
    overdue: bool
    archived: bool

    @classmethod
    def from_task(cls, task: Task, today: date, now: datetime) -> "TaskOut":
        archived = task.archived(now)
        return cls(
            **{k: getattr(task, k) for k in TaskCreate.model_fields},
            id=task.id,
            transfer_id=task.transfer_id,
            restored_at=task.restored_at.astimezone(UTC) if task.restored_at else None,
            created_at=task.created_at.astimezone(UTC),
            completed_at=task.completed_at.astimezone(UTC) if task.completed_at else None,
            archive_at=task.archive_at.astimezone(UTC) if task.archive_at else None,
            project=task.project,
            archived=archived,
            overdue=not archived and task.overdue(today),
        )


class Page[T](BaseModel):
    items: list[T]
    total: int
    offset: int
    limit: int


class Stats(BaseModel):
    today: date
    total: int
    due_today: int
    overdue: int
    done: int
    archived: int
    next_archive_in: float | None
