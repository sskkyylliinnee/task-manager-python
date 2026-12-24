from datetime import date, datetime, timedelta
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Status(StrEnum):
    TODO = "todo"
    DOING = "doing"
    DONE = "done"


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("length(btrim(name)) > 0", name="ck_projects_name"),
        CheckConstraint(
            "color IN ('purple','indigo','blue','sky','cyan','teal','green','lime',"
            "'yellow','orange','coral','red','pink','magenta','brown','slate')",
            name="ck_projects_color",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(48), unique=True)
    color: Mapped[str] = mapped_column(String(10))


class Preferences(Base):
    __tablename__ = "preferences"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_preferences_singleton"),
        CheckConstraint("theme IN ('light','dark')", name="ck_preferences_theme"),
        CheckConstraint("archive_days BETWEEN 1 AND 365", name="ck_preferences_days"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    theme: Mapped[str] = mapped_column(String(5), server_default="light")
    archive_days: Mapped[int] = mapped_column(server_default="1")
    auto_archive: Mapped[bool] = mapped_column(server_default=text("true"))
    check_updates: Mapped[bool] = mapped_column(server_default=text("true"))
    seen_version: Mapped[str] = mapped_column(String(32), server_default="0.2")

    @property
    def archive_delay(self) -> int | None:
        return self.archive_days if self.auto_archive else None


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("length(btrim(title)) > 0", name="ck_tasks_title"),
        CheckConstraint("status IN ('todo','doing','done')", name="ck_tasks_status"),
        CheckConstraint("priority IN ('low','medium','high')", name="ck_tasks_priority"),
        CheckConstraint(
            "(status = 'done' AND completed_at IS NOT NULL "
            "AND (restored_at IS NULL OR restored_at >= completed_at) "
            "AND (archive_at IS NULL OR archive_at >= coalesce(restored_at, completed_at))) OR "
            "(status <> 'done' AND completed_at IS NULL AND restored_at IS NULL)",
            name="ck_tasks_archive",
        ),
        Index("ix_tasks_archive_at", "archive_at", postgresql_where=text("archive_at IS NOT NULL")),
        Index("ix_tasks_status_due_id", "status", "due_date", "id"),
        Index("ix_tasks_due_id", "due_date", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transfer_id: Mapped[UUID] = mapped_column(unique=True, server_default=text("gen_random_uuid()"))
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(3000), server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[str] = mapped_column(String(10), server_default="todo")
    priority: Mapped[str] = mapped_column(String(10), server_default="medium")
    due_date: Mapped[date | None]

    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archive_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    project: Mapped[Project | None] = relationship(lazy="raise")

    def complete(self, now: datetime, days: int | None) -> None:
        self.status = Status.DONE
        self.restored_at = None
        self.completed_at = now
        self.archive_at = now + timedelta(days=days) if days is not None else None

    def reopen(self, status: Status) -> None:
        self.status = status
        self.completed_at = self.archive_at = self.restored_at = None

    def archived(self, now: datetime) -> bool:
        return self.archive_at is not None and self.archive_at <= now

    def restore(self, now: datetime, days: int | None) -> None:
        if self.status == Status.DONE:
            self.restored_at = now
            self.archive_at = now + timedelta(days=days) if days is not None else None
        else:
            self.archive_at = None

    def overdue(self, today: date) -> bool:
        return self.status != Status.DONE and self.due_date is not None and self.due_date < today
