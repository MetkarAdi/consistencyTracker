"""Exercise an existing workspace upgrade on an isolated SQLite database."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys


def test_upgrade_preserves_records_and_imports_revision_history(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    database = tmp_path / "upgrade.db"
    url = "sqlite:///" + database.as_posix()
    env = {**os.environ, "DATABASE_URL": url, "MIGRATION_DATABASE_URL": url}

    def migrate(revision):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision],
                       cwd=backend, env=env, check=True, capture_output=True, text=True)

    migrate("0016")
    with closing(sqlite3.connect(database)) as db:
        user = db.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        task = db.execute("INSERT INTO planning_tasks (user_id, title, duration_minutes, status) "
                          "VALUES (?, 'Existing task', 30, 'open')", (user,)).lastrowid
        db.execute("INSERT INTO record_revisions (user_id, resource, record_id, action, snapshot) "
                   "VALUES (?, 'planning_tasks', ?, 'create', ?)",
                   (user, task, json.dumps({"title": "Existing task"})))
        db.commit()
    migrate("head")
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT title, duration_minutes FROM planning_tasks WHERE id = ?", (task,)).fetchone() == ("Existing task", 30)
        actor, source, after, reversible = db.execute(
            "SELECT actor, source, after, reversible FROM activity_audits WHERE resource = 'planning_tasks'").fetchone()
        assert (actor, source, reversible) == ("unknown", "record_revision", 0)
        assert json.loads(after)["title"] == "Existing task"
