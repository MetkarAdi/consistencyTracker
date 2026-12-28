from alembic import context
from sqlalchemy import create_engine, pool
from app.config import database_url
from app.db import Base
from app import models

target_metadata = Base.metadata

if context.is_offline_mode():
    context.configure(url=database_url(migration=True), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(database_url(migration=True), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
