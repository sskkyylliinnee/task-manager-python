"""Разрешаем архивирование любого статуса и отдельный отсчёт после возврата."""

import sqlalchemy as sa
from alembic import op

revision = "005"
down_revision = "004"


def upgrade() -> None:
    op.add_column("tasks", sa.Column("restored_at", sa.DateTime(timezone=True)))
    op.drop_constraint("ck_tasks_archive", "tasks", type_="check")
    op.create_check_constraint(
        "ck_tasks_archive",
        "tasks",
        "(status = 'done' AND completed_at IS NOT NULL AND archive_at IS NOT NULL "
        "AND archive_at >= completed_at AND (restored_at IS NULL OR "
        "restored_at BETWEEN completed_at AND archive_at)) OR "
        "(status <> 'done' AND completed_at IS NULL AND restored_at IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_tasks_archive", "tasks", type_="check")
    # В версии 004 незавершённые задачи всегда находятся на доске.
    op.execute(
        "UPDATE tasks SET archive_at = NULL WHERE status <> 'done' AND archive_at IS NOT NULL"
    )
    op.execute("""UPDATE tasks SET archive_at = completed_at + interval '1 microsecond'
                  WHERE status = 'done' AND archive_at = completed_at""")
    op.drop_column("tasks", "restored_at")
    op.create_check_constraint(
        "ck_tasks_archive",
        "tasks",
        "(status = 'done' AND completed_at IS NOT NULL AND archive_at IS NOT NULL "
        "AND archive_at > completed_at) OR "
        "(status <> 'done' AND completed_at IS NULL AND archive_at IS NULL)",
    )
