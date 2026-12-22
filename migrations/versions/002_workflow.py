"""Добавляем сроки, статусы и приоритеты без потери старых задач."""

import sqlalchemy as sa
from alembic import op

revision = "002"
down_revision = "001"


def upgrade() -> None:
    op.add_column(
        "tasks", sa.Column("status", sa.String(10), server_default="todo", nullable=False)
    )
    op.add_column(
        "tasks", sa.Column("priority", sa.String(10), server_default="medium", nullable=False)
    )
    op.add_column("tasks", sa.Column("due_date", sa.Date()))
    op.create_check_constraint("ck_tasks_status", "tasks", "status IN ('todo','doing','done')")
    op.create_check_constraint("ck_tasks_priority", "tasks", "priority IN ('low','medium','high')")
    op.create_index("ix_tasks_status_due_id", "tasks", ["status", "due_date", "id"])
    op.create_index("ix_tasks_due_id", "tasks", ["due_date", "id"])


def downgrade() -> None:
    op.drop_index("ix_tasks_due_id")
    op.drop_index("ix_tasks_status_due_id")
    op.drop_constraint("ck_tasks_priority", "tasks", type_="check")
    op.drop_constraint("ck_tasks_status", "tasks", type_="check")
    for field in ("priority", "status", "due_date"):
        op.drop_column("tasks", field)
