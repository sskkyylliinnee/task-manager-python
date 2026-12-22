"""Объединяем задачи в проекты, старые задачи остаются без проекта."""

import sqlalchemy as sa
from alembic import op

revision = "003"
down_revision = "002"


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(48), nullable=False, unique=True),
        sa.Column("color", sa.String(10), nullable=False),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_projects_name"),
        sa.CheckConstraint(
            "color IN ('blue','green','purple','orange','pink')", name="ck_projects_color"
        ),
    )
    op.add_column("tasks", sa.Column("project_id", sa.Integer()))
    op.create_foreign_key(
        "fk_tasks_project", "tasks", "projects", ["project_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_tasks_project_id", "tasks", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_tasks_project_id")
    op.drop_constraint("fk_tasks_project", "tasks", type_="foreignkey")
    op.drop_column("tasks", "project_id")
    op.drop_table("projects")
