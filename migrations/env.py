from alembic import context
from sqlalchemy import create_engine, pool

from app.config import settings
from app.models import Base


def migrate() -> None:
    engine = create_engine(settings().connection(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=Base.metadata, compare_server_default=True
        )
        with context.begin_transaction():
            context.run_migrations()


migrate()
