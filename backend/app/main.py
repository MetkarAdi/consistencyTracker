from fastapi import FastAPI
from pydantic import BaseModel
from sqlalchemy import text
from app.db import engine, SessionLocal
from app.models import AIUsage
from app.crud import router
from app.sync_routes import router as sync_router
from app.analytics_routes import router as analytics_router
from app.schedule_routes import router as schedule_router
from app.planning_routes import router as planning_router
from app.document_routes import router as document_router
from app.ai import Task, generate
from pydantic import Field

app = FastAPI(title="Consistency OS", version="0.1.0")
app.include_router(router)
app.include_router(sync_router)
app.include_router(analytics_router)
app.include_router(schedule_router)
app.include_router(planning_router)
app.include_router(document_router)


class ProposalRequest(BaseModel):
    task: Task
    instruction: str = Field(min_length=1, max_length=20000)
    context: dict = Field(default_factory=dict)


@app.post("/ai/proposals")
def propose(body: ProposalRequest):
    # Context is supplied explicitly. No database records are retrieved or changed.
    result = generate(body.task, body.instruction, body.context)
    with SessionLocal.begin() as db:
        db.add(AIUsage(task=body.task, attempts=result["attempts"]))
    return result


class HealthResponse(BaseModel):
    status: str
    service: str


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="consistency-os")


@app.get("/health/database")
def database_health() -> dict[str, str]:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok"}
