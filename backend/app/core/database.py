from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


def _create_engine(database_url: str):
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


engine = _create_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def init_db(target_engine=None) -> None:
    # Ensure all ORM models are registered before creating tables
    import app.models.approval  # noqa: F401
    import app.models.audit  # noqa: F401
    import app.models.checkpoint  # noqa: F401
    import app.models.evaluation  # noqa: F401
    import app.models.operation  # noqa: F401
    import app.models.policy  # noqa: F401
    import app.models.tool  # noqa: F401

    Base.metadata.create_all(bind=target_engine or engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
