from datetime import datetime
from sqlalchemy import Column, Date, DateTime, Float, ForeignKey, Integer, JSON, LargeBinary, String, Text, Boolean, func
from sqlalchemy.orm import relationship
from app.db import Base


class Workspace(Base):
    __tablename__ = "workspaces"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

# Field tokens describe domain data. References use ref:<table>.
SPECS = {
    "users": {"display_name": "str"},
    "profiles": {"bio": "text", "timezone": "str"},
    "settings": {"preferences": "json"},
    "availability": {"weekday": "int", "start_minute": "int", "end_minute": "int"},
    "commitments": {"title": "str", "starts_at": "datetime", "ends_at": "datetime"},
    "office_projects": {"name": "str", "description": "text"},
    "office_tasks": {"project_id": "ref:office_projects", "title": "str", "status": "str"},
    "office_activity_logs": {"task_id": "ref:office_tasks", "occurred_at": "datetime", "minutes": "int", "notes": "text"},
    "skills": {"name": "str", "level": "int"},
    "subjects": {"name": "str", "term": "str"},
    "topics": {"subject_id": "ref:subjects", "name": "str"},
    "exams": {"subject_id": "ref:subjects", "title": "str", "exam_date": "date"},
    "study_sessions": {"topic_id": "ref:topics", "started_at": "datetime", "minutes": "int"},
    "materials": {"subject_id": "ref:subjects", "title": "str", "url": "str"},
    "practice_records": {"topic_id": "ref:topics", "recorded_at": "datetime", "score": "float"},
    "fitness_profiles": {"goals": "text", "experience": "str"},
    "equipment": {"name": "str"},
    "exercises": {"name": "str", "equipment_id": "ref:equipment"},
    "workouts": {"title": "str", "started_at": "datetime"},
    "workout_sets": {"workout_id": "ref:workouts", "exercise_id": "ref:exercises", "reps": "int", "load_kg": "float"},
    "fitness_metrics": {"name": "str", "value": "float", "recorded_at": "datetime", "unit": "str"},
    "restrictions": {"description": "text", "active": "bool"},
    "planning_tasks": {"title": "str", "duration_minutes": "int", "status": "str"},
    "plan_versions": {"title": "str", "version": "int", "state": "str", "parent_id": "ref:plan_versions"},
    "schedule_blocks": {"plan_version_id": "ref:plan_versions", "task_id": "ref:planning_tasks", "starts_at": "datetime", "ends_at": "datetime"},
    "planning_constraints": {"description": "text", "active": "bool"},
    "ai_runs": {"provider": "str", "status": "str", "created_on": "datetime"},
    "recommendations": {"run_id": "ref:ai_runs", "content": "text"},
    "feedback": {"recommendation_id": "ref:recommendations", "rating": "int", "notes": "text"},
    "daily_logs": {"log_date": "date", "notes": "text"},
    "activity_events": {"daily_log_id": "ref:daily_logs", "kind": "str", "occurred_at": "datetime", "minutes": "int"},
    "weekly_reviews": {"week_start": "date", "summary": "text"},
}
TYPES = {"str": String(255), "text": Text(), "int": Integer(), "float": Float(),
         "date": Date(), "datetime": DateTime(timezone=True), "bool": Boolean(), "json": JSON()}
MODELS = {}
for table, fields in SPECS.items():
    attrs = {
        "__tablename__": table,
        "id": Column(Integer, primary_key=True),
        "created_at": Column(DateTime(timezone=True), server_default=func.now(), nullable=False),
        "archived_at": Column(DateTime(timezone=True), nullable=True),
    }
    if table != "users":
        attrs["user_id"] = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    for field, kind in fields.items():
        if kind.startswith("ref:"):
            attrs[field] = Column(Integer, ForeignKey(kind[4:] + ".id"), nullable=True, index=True)
        else:
            attrs[field] = Column(TYPES[kind], nullable=True)
    MODELS[table] = type("".join(part.title() for part in table.split("_")), (Base,), attrs)

for table, model in MODELS.items():
    if table != "users":
        model.user = relationship(MODELS["users"], foreign_keys=[model.user_id])
    for field, kind in SPECS[table].items():
        if kind.startswith("ref:"):
            target = MODELS[kind[4:]]
            setattr(model, field.removesuffix("_id"), relationship(
                target, foreign_keys=[getattr(model, field)],
                **({"remote_side": [target.id]} if target is model else {})))


class RecordRevision(Base):
    __tablename__ = "record_revisions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    resource = Column(String(80), nullable=False)
    record_id = Column(Integer, nullable=False)
    action = Column(String(20), nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AIUsage(Base):
    __tablename__ = "ai_usage"
    id = Column(Integer, primary_key=True)
    task = Column(String(40), nullable=False)
    attempts = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class AcademicImport(Base):
    """Approved extraction, including original unit labels and assessment metadata."""
    __tablename__ = "academic_imports"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    fingerprint = Column(String(64), nullable=False, index=True)
    document = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class PlanningVersion(Base):
    __tablename__ = "planning_versions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    parent_id = Column(Integer, ForeignKey("planning_versions.id"), nullable=True)
    kind = Column(String(20), nullable=False)
    state = Column(String(20), nullable=False)
    limits = Column(JSON, nullable=False)
    proposal = Column(JSON, nullable=False)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PlanningEvent(Base):
    __tablename__ = "planning_events"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class ScheduleVersion(Base):
    __tablename__ = "schedule_versions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    parent_id = Column(Integer, ForeignKey("schedule_versions.id"))
    state = Column(String(20), nullable=False)
    request = Column(JSON, nullable=False)
    result = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    approved_at = Column(DateTime(timezone=True))


class ScheduleActual(Base):
    __tablename__ = "schedule_actuals"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    version_id = Column(Integer, ForeignKey("schedule_versions.id"), nullable=False)
    item_id = Column(String(80), nullable=False)
    actual_minutes = Column(Integer, nullable=False)
    complete = Column(Boolean, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class ReviewProposal(Base):
    __tablename__ = "review_proposals"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    week_start = Column(Date, nullable=False)
    state = Column(String(20), nullable=False)
    metrics = Column(JSON, nullable=False)
    suggestions = Column(JSON, nullable=False)
    provider = Column(String(80))
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    decided_at = Column(DateTime(timezone=True))

class SyncEntity(Base):
    __tablename__ = "sync_entities"
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    id = Column(String(36), primary_key=True)
    kind = Column(String(20), nullable=False)
    revision = Column(Integer, nullable=False)
    payload = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SyncChange(Base):
    __tablename__ = "sync_changes"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    entity_id = Column(String(36), nullable=False)
    kind = Column(String(20), nullable=False)
    revision = Column(Integer, nullable=False)
    payload = Column(JSON, nullable=False)


class SyncReceipt(Base):
    __tablename__ = "sync_receipts"
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    operation_id = Column(String(36), primary_key=True)
    result = Column(JSON, nullable=False)

class StoredDocument(Base):
    __tablename__ = "stored_documents"
    id = Column(Integer, primary_key=True)
    import_id = Column(Integer, ForeignKey("academic_imports.id"), nullable=False, unique=True)
    bucket = Column(String(100), nullable=True)
    object_path = Column(String(500), nullable=True)
    storage_backend = Column(String(20), nullable=False, server_default='supabase')
    content = Column(LargeBinary, nullable=True)
    content_type = Column(String(150), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
