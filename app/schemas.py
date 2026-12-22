from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import Priority, Status, Task

Title = Annotated[str, Field(min_length=1, max_length=160)]
Description = Annotated[str, Field(max_length=3000)]
Id = Annotated[int, Field(gt=0, le=2147483647)]
Color = Literal["blue", "green", "purple", "orange", "pink"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProjectCreate(Input):
    name: str = Field(min_length=1, max_length=48)
    color: Color = "purple"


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
    created_at: datetime
    project: ProjectOut | None
    overdue: bool

    @classmethod
    def from_task(cls, task: Task, today: date) -> "TaskOut":
        return cls(
            **{k: getattr(task, k) for k in TaskCreate.model_fields},
            id=task.id,
            created_at=task.created_at,
            project=task.project,
            overdue=task.overdue(today),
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
