"""Перенос задач и параметры обновлений."""

import sqlalchemy as sa
from alembic import op

revision = "008"
down_revision = "007"


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column(
            "transfer_id", sa.Uuid(), nullable=False, server_default=sa.text("gen_random_uuid()")
        ),
    )
    op.create_unique_constraint("uq_tasks_transfer_id", "tasks", ["transfer_id"])
    op.add_column(
        "preferences",
        sa.Column("check_updates", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "preferences",
        sa.Column("seen_version", sa.String(32), nullable=False, server_default="0.2"),
    )


def downgrade() -> None:
    op.drop_column("preferences", "seen_version")
    op.drop_column("preferences", "check_updates")
    op.drop_column("tasks", "transfer_id")
