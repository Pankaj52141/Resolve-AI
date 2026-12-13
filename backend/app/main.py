from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .agent.orchestrator import recover_interrupted_runs
from .config import get_settings
from .db import Base, engine, session_scope
from .followup import start_scheduler, stop_scheduler
from .routes import auth, cases, evals, knowledge, ops
from .seed import seed_all

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    with session_scope() as db:
        seed_all(db)
    recover_interrupted_runs()
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_origin_regex=settings.allowed_origin_regex or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(cases.router)
app.include_router(knowledge.router)
app.include_router(ops.router)
app.include_router(evals.router)


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "app": settings.app_name,
        "llm_configured": settings.llm_configured,
        "model": settings.llm_model,
    }
