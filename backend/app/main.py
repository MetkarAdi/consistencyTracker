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
from app.conversation_routes import router as conversation_router
from app.ai import Task, generate
from app.orchestration import agent_catalog
from app.personal_context_routes import router as personal_context_router
from app.automation_routes import router as automation_router
from app.progression_routes import router as progression_router
from app.workspace_centre import router as workspace_centre_router
from app.work_queue import router as work_queue_router
from app.request_errors import configure_logging, install_error_handling
from pydantic import Field

app = FastAPI(title="Consistency OS", version="0.1.0")
configure_logging()
install_error_handling(app)
app.include_router(router)
app.include_router(sync_router)
app.include_router(analytics_router)
app.include_router(schedule_router)
app.include_router(planning_router)
app.include_router(document_router)
app.include_router(conversation_router)
app.include_router(personal_context_router)
app.include_router(automation_router)
app.include_router(progression_router)
app.include_router(workspace_centre_router)
app.include_router(work_queue_router)

@app.get("/ai/agents")
def agents():
    return agent_catalog()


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
