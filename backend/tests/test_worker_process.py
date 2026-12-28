"""The standalone worker processes due jobs without a browser session."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.automation import AutomationConfig
from app.db import Base
from app.models import Automation, AutomationNotice, AutomationRun, MODELS


def test_standalone_worker_persists_and_deduplicates_notices(tmp_path):
    path = tmp_path / "worker.db"
    url = "sqlite:///" + path.as_posix()
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        user = MODELS["users"](display_name="Worker test")
        db.add(user)
        db.flush()
        for title, offset in (("First", 1), ("Second", 2)):
            db.add(MODELS["commitments"](user_id=user.id, title=title,
                starts_at=now + timedelta(hours=offset), ends_at=now + timedelta(hours=offset + 2)))
        config = AutomationConfig(checks=["conflicts"]).model_dump()
        db.add(Automation(user_id=user.id, name="Conflict monitor", kind="monitor",
            permission="recommend", enabled=True, config=config, state={}, revision=1,
            failures=0, next_run_at=now - timedelta(seconds=1)))
        db.commit()
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": url}
    for _ in range(2):
        subprocess.run([sys.executable, "-m", "app.automation_worker", "--once"],
                       cwd=backend, env=env, check=True, capture_output=True, text=True)
    with Session(engine) as db:
        assert len(list(db.scalars(select(AutomationRun)))) == 1
        assert any(n.title == "Schedule conflict" for n in db.scalars(select(AutomationNotice)))
    engine.dispose()
