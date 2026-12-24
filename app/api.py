import logging
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from sqlalchemy import func, literal_column, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.calendar import Now, Today
from app.db import SessionDep
from app.models import Preferences, Priority, Project, Status, Task
from app.schemas import (
    BoardSettings,
    Id,
    Page,
    ProjectCreate,
    ProjectOut,
    ProjectPatch,
    Stats,
    TaskCreate,
    TaskOut,
    TaskPatch,
)

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=2147483647)]


@router.get("/settings")
def get_settings(db: SessionDep) -> BoardSettings:
    return BoardSettings.model_validate(db.get(Preferences, 1))


@router.put("/settings")
def save_settings(body: BoardSettings, db: SessionDep, now: Now) -> BoardSettings:
    with db.begin():
        prefs = db.get(Preferences, 1, with_for_update=True)
        prefs.theme = body.theme
        if "check_updates" in body.model_fields_set:
            prefs.check_updates = body.check_updates
        previous = prefs.archive_delay
        prefs.archive_days = body.archive_days
        if "auto_archive" in body.model_fields_set:
            prefs.auto_archive = body.auto_archive
        if previous != prefs.archive_delay:
            # Не трогаем архив. При включении даём полный срок даже давним задачам.
            if not prefs.auto_archive:
                deadline = None
            elif previous is None:
                deadline = now + timedelta(days=prefs.archive_days)
            else:
                shift = literal_column("interval '24 hours'") * (prefs.archive_days - previous)
                deadline = Task.archive_at + shift
            db.execute(
                update(Task)
                .where(Task.status == Status.DONE, outside_archive(now))
                .values(archive_at=deadline)
                .execution_options(synchronize_session=False)
            )
        return BoardSettings.model_validate(prefs)


def outside_archive(now: datetime):
    return or_(Task.archive_at.is_(None), Task.archive_at > now)


@router.get("/stats")
def stats(db: SessionDep, day: Today, now: Now) -> Stats:
    count = func.count()
    total, today_count, overdue, done, archived, next_at = db.execute(
        select(
            count.filter(outside_archive(now)),
            count.filter(outside_archive(now), Task.due_date == day, Task.status != Status.DONE),
            count.filter(outside_archive(now), Task.due_date < day, Task.status != Status.DONE),
            count.filter(Task.status == Status.DONE, outside_archive(now)),
            count.filter(Task.archive_at <= now),
            func.min(Task.archive_at).filter(Task.archive_at > now),
        ).select_from(Task)
    ).one()
    return Stats(
        today=day,
        total=total,
        due_today=today_count,
        overdue=overdue,
        done=done,
        archived=archived,
        next_archive_in=(next_at - now).total_seconds() if next_at else None,
    )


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


def lock_project(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id, with_for_update=True)
    if project is None:
        raise HTTPException(404, "Проект не найден")
    return project


@router.patch("/projects/{project_id}")
def edit_project(project_id: Id, body: ProjectPatch, db: SessionDep) -> ProjectOut:
    try:
        with db.begin():
            project = lock_project(db, project_id)
            for field, value in body.model_dump(exclude_unset=True).items():
                setattr(project, field, value)
            db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Проект с таким названием уже существует") from exc
    return ProjectOut.model_validate(project)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: Id, db: SessionDep) -> Response:
    with db.begin():
        # ON DELETE SET NULL сохраняет и активные, и архивные задачи.
        db.delete(lock_project(db, project_id))
    return Response(status_code=204)


@router.get("/tasks")
def tasks(
    db: SessionDep,
    day: Today,
    now: Now,
    scope: Literal["active", "archive", "all"] = "active",
    status: Status | None = None,
    priority: Priority | None = None,
    project_id: Id | None = None,
    due: Literal["today", "overdue"] | None = None,
    q: Annotated[str, Query(max_length=160)] = "",
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[TaskOut]:
    conditions = []
    if scope == "active":
        conditions.append(outside_archive(now))
    elif scope == "archive":
        conditions.append(Task.archive_at <= now)
    if status:
        conditions.append(Task.status == status)
    if priority:
        conditions.append(Task.priority == priority)
    if project_id:
        conditions.append(Task.project_id == project_id)
    if due:
        conditions.extend(
            [
                outside_archive(now),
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
    sort_key = Task.archive_at.desc() if scope == "archive" else Task.due_date.asc().nulls_last()
    query = (
        select(Task)
        .where(*conditions)
        .options(joinedload(Task.project))
        .order_by(sort_key, Task.id)
        .limit(limit)
        .offset(offset)
    )
    return Page[TaskOut](
        items=[TaskOut.from_task(row, day, now) for row in db.scalars(query)],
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


def apply_fields(db: Session, task: Task, body: TaskPatch | TaskCreate, now: datetime) -> None:
    fields = body.model_dump(exclude_unset=True)
    if "project_id" in fields:
        key = fields.pop("project_id")
        task.project = db.get(Project, key) if key else None
        if key and task.project is None:
            raise HTTPException(422, "Проект не найден")
    archived = fields.pop("archived", None)
    status = fields.pop("status", None)
    if status and status != task.status:
        if status == Status.DONE:
            prefs = db.get(Preferences, 1, with_for_update={"read": True})
            task.complete(now, prefs.archive_delay)
        else:
            task.reopen(status)
    if archived is True and not task.archived(now):
        task.archive_at = now
    elif archived is False and task.archived(now):
        prefs = db.get(Preferences, 1, with_for_update={"read": True})
        task.restore(now, prefs.archive_delay)
    for name, value in fields.items():
        setattr(task, name, value)


@router.get("/tasks/{task_id}")
def get_task(task_id: Id, db: SessionDep, day: Today, now: Now) -> TaskOut:
    return TaskOut.from_task(find_task(db, task_id), day, now)


@router.post("/tasks", status_code=201)
def create_task(
    body: TaskCreate, db: SessionDep, day: Today, now: Now, response: Response
) -> TaskOut:
    with db.begin():
        task = Task(project=None)
        apply_fields(db, task, body, now)
        db.add(task)
        db.flush()
        result = TaskOut.from_task(task, day, now)
    response.headers["Location"] = f"/api/tasks/{task.id}"
    logger.info("Создана задача id=%s", task.id)
    return result


@router.patch("/tasks/{task_id}")
def edit_task(task_id: Id, body: TaskPatch, db: SessionDep, day: Today, now: Now) -> TaskOut:
    with db.begin():
        task = find_task(db, task_id, lock=True)
        apply_fields(db, task, body, now)
        db.flush()
        result = TaskOut.from_task(task, day, now)
    logger.info("Изменена задача id=%s", task.id)
    return result


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: Id, db: SessionDep) -> Response:
    with db.begin():
        db.delete(find_task(db, task_id, lock=True))
    logger.info("Удалена задача id=%s", task_id)
    return Response(status_code=204)
