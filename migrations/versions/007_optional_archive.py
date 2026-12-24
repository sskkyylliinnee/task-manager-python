"""Автоматический перенос выполненных задач можно отключить."""

import sqlalchemy as sa
from alembic import op

revision = "007"
down_revision = "006"


def upgrade() -> None:
    op.add_column(
        "preferences",
        sa.Column("auto_archive", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.drop_constraint("ck_tasks_archive", "tasks", type_="check")
    op.create_check_constraint(
        "ck_tasks_archive",
        "tasks",
        "(status = 'done' AND completed_at IS NOT NULL "
        "AND (restored_at IS NULL OR restored_at >= completed_at) "
        "AND (archive_at IS NULL OR archive_at >= coalesce(restored_at, completed_at))) OR "
        "(status <> 'done' AND completed_at IS NULL AND restored_at IS NULL)",
    )


def downgrade() -> None:
    op.execute("""
        UPDATE tasks SET archive_at = greatest(now(), restored_at, completed_at)
            + interval '24 hours' * preferences.archive_days
        FROM preferences WHERE status = 'done' AND archive_at IS NULL
    """)
    op.drop_constraint("ck_tasks_archive", "tasks", type_="check")
    op.create_check_constraint(
        "ck_tasks_archive",
        "tasks",
        "(status = 'done' AND completed_at IS NOT NULL AND archive_at IS NOT NULL "
        "AND archive_at >= completed_at AND (restored_at IS NULL OR "
        "restored_at BETWEEN completed_at AND archive_at)) OR "
        "(status <> 'done' AND completed_at IS NULL AND restored_at IS NULL)",
    )
    op.drop_column("preferences", "auto_archive")
