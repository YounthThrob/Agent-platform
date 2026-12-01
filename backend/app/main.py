from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import approvals, audit, checkpoints, confirmations, evaluation, execution, mcp, operations, policies, tools
from app.core.config import settings
from app.core.database import SessionLocal, init_db
from app.seed.demo_data import seed_demo_data


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if settings.auto_seed_demo_data:
        db = SessionLocal()
        try:
            seed_demo_data(db)
        finally:
            db.close()
    yield


def create_app(*, enable_lifespan: bool = True) -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan if enable_lifespan else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(tools.router)
    app.include_router(execution.router)
    app.include_router(operations.router)
    app.include_router(confirmations.router)
    app.include_router(approvals.router)
    app.include_router(checkpoints.router)
    app.include_router(policies.router)
    app.include_router(audit.router)
    app.include_router(evaluation.router)
    app.include_router(mcp.router)

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "service": settings.app_name, "version": settings.app_version}

    return app


app = create_app()
