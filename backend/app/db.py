from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import database_url, get_settings


class Base(DeclarativeBase):
    pass


url = database_url()
options = {}
if url.startswith("postgresql"):
    settings = get_settings()
    options.update(pool_size=settings.database_pool_size, max_overflow=settings.database_max_overflow,
                   pool_recycle=300, pool_timeout=30)
engine = create_engine(url, pool_pre_ping=True, **options)
if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
