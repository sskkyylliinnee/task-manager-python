"""Сохраняем настройки доски и время перехода выполненных задач в архив."""

import sqlalchemy as sa
from alembic import op

revision = "004"
down_revision = "003"


def upgrade() -> None:
    preferences = op.create_table(
        "preferences",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("theme", sa.String(5), server_default="light", nullable=False),
        sa.Column("archive_days", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint("id = 1", name="ck_preferences_singleton"),
        sa.CheckConstraint("theme IN ('light','dark')", name="ck_preferences_theme"),
        sa.CheckConstraint("archive_days BETWEEN 1 AND 365", name="ck_preferences_days"),
    )
    op.bulk_insert(preferences, [{"id": 1}])
    op.add_column("tasks", sa.Column("completed_at", sa.DateTime(timezone=True)))
    op.add_column("tasks", sa.Column("archive_at", sa.DateTime(timezone=True)))
    # Для старых записей точное время завершения неизвестно.
    op.execute("""UPDATE tasks SET completed_at = now(), archive_at = now() + interval '24 hours'
                  WHERE status = 'done'""")
    op.create_check_constraint(
        "ck_tasks_archive",
        "tasks",
        "(status = 'done' AND completed_at IS NOT NULL AND archive_at IS NOT NULL "
        "AND archive_at > completed_at) OR "
        "(status <> 'done' AND completed_at IS NULL AND archive_at IS NULL)",
    )
    op.create_index(
        "ix_tasks_archive_at",
        "tasks",
        ["archive_at"],
        postgresql_where=sa.text("archive_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_tasks_archive_at")
    op.drop_constraint("ck_tasks_archive", "tasks", type_="check")
    op.drop_column("tasks", "archive_at")
    op.drop_column("tasks", "completed_at")
    op.drop_table("preferences")
