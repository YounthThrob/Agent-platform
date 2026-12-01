from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import create_app


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    import app.models.approval  # noqa: F401
    import app.models.audit  # noqa: F401
    import app.models.checkpoint  # noqa: F401
    import app.models.evaluation  # noqa: F401
    import app.models.operation  # noqa: F401
    import app.models.policy  # noqa: F401
    import app.models.tool  # noqa: F401
    from app.adapters.mock_high_risk_writes import reset_high_risk_write_stores
    from app.adapters.mock_writes import reset_mock_write_stores
    from app.services.resilience import reset_resilience_state

    reset_mock_write_stores()
    reset_high_risk_write_stores()
    reset_resilience_state()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    app = create_app(enable_lifespan=False)

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
