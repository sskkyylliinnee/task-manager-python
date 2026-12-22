"""Расширяем палитру проектов с пяти до шестнадцати цветов."""

from alembic import op

revision = "006"
down_revision = "005"


def upgrade() -> None:
    op.drop_constraint("ck_projects_color", "projects", type_="check")
    op.create_check_constraint(
        "ck_projects_color",
        "projects",
        "color IN ('purple','indigo','blue','sky','cyan','teal','green','lime',"
        "'yellow','orange','coral','red','pink','magenta','brown','slate')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_projects_color", "projects", type_="check")
    # Старые версии не распознают новые цвета. Сохраняем проекты и связи.
    op.execute(
        "UPDATE projects SET color = 'purple' "
        "WHERE color NOT IN ('blue','green','purple','orange','pink')"
    )
    op.create_check_constraint(
        "ck_projects_color",
        "projects",
        "color IN ('blue','green','purple','orange','pink')",
    )
