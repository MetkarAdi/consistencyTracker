from datetime import date, datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, create_model, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db import SessionLocal
from app.models import MODELS, SPECS, RecordRevision
from app.activity_audit import capture, log_change, SAFE_RESOURCES

router = APIRouter(prefix="/records")


def session():
    with SessionLocal() as db:
        yield db


PY_TYPES = {"str": str, "text": str, "int": int, "float": float, "date": date,
            "datetime": datetime, "bool": bool, "json": dict[str, Any]}


class RecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_ranges(self):
        values = self.model_dump()
        if "weekday" in values and values["weekday"] is not None and not 0 <= values["weekday"] <= 6:
            raise ValueError("weekday must be between 0 and 6")
        for key in ("start_minute", "end_minute"):
            if values.get(key) is not None and not 0 <= values[key] <= 1440:
                raise ValueError("minutes must be between 0 and 1440")
        for key in ("minutes", "duration_minutes", "reps", "load_kg", "version"):
            if values.get(key) is not None and values[key] < 0:
                raise ValueError(f"{key} cannot be negative")
        for start, end in (("starts_at", "ends_at"), ("start_minute", "end_minute")):
            if values.get(start) is not None and values.get(end) is not None:
                try:
                    if values[end] <= values[start]:
                        raise ValueError(f"{end} must follow {start}")
                except TypeError as exc:
                    raise ValueError("Use consistent timezone offsets") from exc
        return self


def input_schema(table: str, partial: bool = False):
    fields = {}
    if table != "users" and not partial:
        fields["user_id"] = (int, Field(gt=0))
    for name, kind in SPECS[table].items():
        typ = int if kind.startswith("ref:") else PY_TYPES[kind]
        if partial or name == "parent_id":
            fields[name] = (typ | None, None)
        else:
            fields[name] = (typ, Field(min_length=1, max_length=255) if typ is str and kind == "str" else ...)
    return create_model(table.title() + ("Patch" if partial else "Create"), __base__=RecordInput, **fields)


def serialize(row):
    return {column.key: getattr(row, column.key) for column in row.__table__.columns}


def snapshot(db, table, row, action, *, before=None, actor="user", source="records", reason=None, audit=True):
    data = serialize(row)
    for key, value in data.items():
        if isinstance(value, (date, datetime)):
            data[key] = value.isoformat()
    db.add(RecordRevision(user_id=getattr(row, "user_id", row.id if table == "users" else None),
                          resource=table, record_id=row.id, action=action, snapshot=data))
    if audit:
        user = getattr(row, "user_id", None)
        after = capture(row)
        reversible = table in SAFE_RESOURCES and (action == "create" or
                     (action in ("update", "archive") and before is not None))
        log_change(db, user, actor, source, action, table, row.id,
                   reason or f"{action.capitalize()} {table.replace('_', ' ')}", before, after, reversible)


def commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(422, "A referenced record does not exist") from exc


def find(db, model, record_id):
    row = db.get(model, record_id)
    if row is None:
        raise HTTPException(404, "Record not found")
    return row


def assert_editable(db, table, row):
    if table == "plan_versions" and row.state == "approved":
        raise HTTPException(409, "Approved plans are immutable. Create a new version.")
    if table == "schedule_blocks":
        plan = db.get(MODELS["plan_versions"], row.plan_version_id)
        if plan and plan.state == "approved":
            raise HTTPException(409, "Approved plan blocks are immutable.")


def register(table):
    model = MODELS[table]
    create_type, patch_type = input_schema(table), input_schema(table, True)

    def list_records(user_id: int | None = None, include_archived: bool = False, db: Session = Depends(session)):
        query = select(model)
        if user_id is not None and table != "users":
            query = query.where(model.user_id == user_id)
        if not include_archived:
            query = query.where(model.archived_at.is_(None))
        return [serialize(row) for row in db.scalars(query.order_by(model.id))]

    def create_record(body: create_type, db: Session = Depends(session)):
        values = body.model_dump()
        if table == "plan_versions" and values.get("state") != "draft":
            raise HTTPException(422, "New plans must be drafts")
        if table == "schedule_blocks":
            plan = db.get(MODELS["plan_versions"], values["plan_version_id"])
            if plan and plan.state == "approved":
                raise HTTPException(409, "Approved plan blocks are immutable")
        row = model(**values)
        db.add(row)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(422, "Invalid reference") from exc
        snapshot(db, table, row, "create")
        commit(db)
        return serialize(row)

    def get_record(record_id: int, db: Session = Depends(session)):
        return serialize(find(db, model, record_id))

    def patch_record(record_id: int, body: patch_type, db: Session = Depends(session)):
        row = find(db, model, record_id)
        assert_editable(db, table, row)
        values = body.model_dump(exclude_unset=True)
        if table == "plan_versions" and "state" in values:
            raise HTTPException(422, "Use the approval endpoint to approve a plan")
        if table == "schedule_blocks" and "plan_version_id" in values:
            plan = db.get(MODELS["plan_versions"], values["plan_version_id"]) if values["plan_version_id"] else None
            if plan and plan.state == "approved":
                raise HTTPException(409, "Approved plan blocks are immutable")
        # Validate combined values for ranges spanning a partial update.
        combined = {key: getattr(row, key) for key in SPECS[table]}
        combined.update(values)
        try:
            create_type.model_validate({**combined, **({"user_id": row.user_id} if table != "users" else {})})
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        before = capture(row)
        for key, value in values.items():
            setattr(row, key, value)
        snapshot(db, table, row, "update", before=before)
        commit(db)
        return serialize(row)

    def archive_record(record_id: int, db: Session = Depends(session)):
        row = find(db, model, record_id)
        assert_editable(db, table, row)
        if row.archived_at is None:
            before = capture(row)
            row.archived_at = datetime.now(timezone.utc)
            snapshot(db, table, row, "archive", before=before)
            commit(db)
        return serialize(row)

    router.add_api_route("/" + table, list_records, methods=["GET"], name="list_" + table)
    router.add_api_route("/" + table, create_record, methods=["POST"], status_code=201, name="create_" + table)
    router.add_api_route("/" + table + "/{record_id}", get_record, methods=["GET"], name="get_" + table)
    router.add_api_route("/" + table + "/{record_id}", patch_record, methods=["PATCH"], name="patch_" + table)
    router.add_api_route("/" + table + "/{record_id}", archive_record, methods=["DELETE"], name="archive_" + table)


for resource in MODELS:
    if resource != "users":
        register(resource)


@router.post("/plan-approval/{record_id}")
def approve_plan(record_id: int, db: Session = Depends(session)):
    row = find(db, MODELS["plan_versions"], record_id)
    if row.state != "draft" or row.archived_at:
        raise HTTPException(409, "Only an active draft can be approved")
    row.state = "approved"
    snapshot(db, "plan_versions", row, "approve")
    commit(db)
    return serialize(row)


@router.get("/metadata")
def metadata():
    return {table: fields for table, fields in SPECS.items() if table != "users"}
