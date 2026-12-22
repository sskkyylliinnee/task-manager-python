import logging
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.calendar import Today
from app.db import SessionDep
from app.models import Priority, Project, Status, Task
from app.schemas import Id, Page, ProjectCreate, ProjectOut, Stats, TaskCreate, TaskOut, TaskPatch

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=2147483647)]


@router.get("/stats")
def stats(db: SessionDep, day: Today) -> Stats:
    count = func.count()
    total, today_count, overdue, done = db.execute(
        select(
            count,
            count.filter(Task.due_date == day, Task.status != Status.DONE),
            count.filter(Task.due_date < day, Task.status != Status.DONE),
            count.filter(Task.status == Status.DONE),
        ).select_from(Task)
    ).one()
    return Stats(today=day, total=total, due_today=today_count, overdue=overdue, done=done)


@router.get("/projects")
def projects(db: SessionDep, limit: Limit = 50, offset: Offset = 0) -> Page[ProjectOut]:
    rows = db.scalars(select(Project).order_by(Project.id).limit(limit).offset(offset))
    return Page[ProjectOut](
        items=rows.all(),
        total=db.scalar(select(func.count(Project.id))),
        limit=limit,
        offset=offset,
    )


@router.post("/projects", status_code=201)
def create_project(body: ProjectCreate, db: SessionDep) -> ProjectOut:
    project = Project(**body.model_dump())
    try:
        with db.begin():
            db.add(project)
            db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Проект с таким названием уже существует") from exc
    return ProjectOut.model_validate(project)


@router.get("/tasks")
def tasks(
    db: SessionDep,
    day: Today,
    status: Status | None = None,
    priority: Priority | None = None,
    project_id: Id | None = None,
    due: Literal["today", "overdue"] | None = None,
    q: Annotated[str, Query(max_length=160)] = "",
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[TaskOut]:
    conditions = []
    if status:
        conditions.append(Task.status == status)
    if priority:
        conditions.append(Task.priority == priority)
    if project_id:
        conditions.append(Task.project_id == project_id)
    if due:
        conditions.extend(
            [
                Task.status != Status.DONE,
                Task.due_date == day if due == "today" else Task.due_date < day,
            ]
        )
    # В локали C PostgreSQL меняет регистр только для ASCII.
    upper = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
    if term := q.strip().lower():
        conditions.append(
            or_(
                func.translate(Task.title, upper, upper.lower()).icontains(term, autoescape=True),
                func.translate(Task.description, upper, upper.lower()).icontains(
                    term, autoescape=True
                ),
            )
        )
    total = db.scalar(select(func.count(Task.id)).where(*conditions))
    query = (
        select(Task)
        .where(*conditions)
        .options(joinedload(Task.project))
        .order_by(Task.due_date.asc().nulls_last(), Task.id)
        .limit(limit)
        .offset(offset)
    )
    return Page[TaskOut](
        items=[TaskOut.from_task(row, day) for row in db.scalars(query)],
        total=total,
        limit=limit,
        offset=offset,
    )


def find_task(db: Session, task_id: int, *, lock: bool = False) -> Task:
    query = select(Task).where(Task.id == task_id).options(joinedload(Task.project))
    if lock:
        query = query.with_for_update(of=Task)
    task = db.scalar(query)
    if task is None:
        raise HTTPException(404, "Задача не найдена")
    return task


def apply_fields(db: Session, task: Task, body: TaskPatch | TaskCreate) -> None:
    fields = body.model_dump(exclude_unset=True)
    if "project_id" in fields:
        key = fields.pop("project_id")
        task.project = db.get(Project, key) if key else None
        if key and task.project is None:
            raise HTTPException(422, "Проект не найден")
    for name, value in fields.items():
        setattr(task, name, value)


@router.get("/tasks/{task_id}")
def get_task(task_id: Id, db: SessionDep, day: Today) -> TaskOut:
    return TaskOut.from_task(find_task(db, task_id), day)


@router.post("/tasks", status_code=201)
def create_task(body: TaskCreate, db: SessionDep, day: Today, response: Response) -> TaskOut:
    with db.begin():
        task = Task(project=None)
        apply_fields(db, task, body)
        db.add(task)
        db.flush()
        result = TaskOut.from_task(task, day)
    response.headers["Location"] = f"/api/tasks/{task.id}"
    logger.info("Создана задача id=%s", task.id)
    return result


@router.patch("/tasks/{task_id}")
def edit_task(task_id: Id, body: TaskPatch, db: SessionDep, day: Today) -> TaskOut:
    with db.begin():
        task = find_task(db, task_id, lock=True)
        apply_fields(db, task, body)
        db.flush()
        result = TaskOut.from_task(task, day)
    logger.info("Изменена задача id=%s", task.id)
    return result


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: Id, db: SessionDep) -> Response:
    with db.begin():
        db.delete(find_task(db, task_id, lock=True))
    logger.info("Удалена задача id=%s", task_id)
    return Response(status_code=204)
