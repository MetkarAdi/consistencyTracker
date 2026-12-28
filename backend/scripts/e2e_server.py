"""Run an isolated backend for browser tests."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="consistency-e2e-") as folder:
    env = os.environ.copy()
    env["DATABASE_URL"] = "sqlite:///" + (Path(folder) / "test.db").as_posix()
    env["MIGRATION_DATABASE_URL"] = env["DATABASE_URL"]
    env["GROQ_API_KEY"] = ""
    env["GEMINI_API_KEY"] = ""
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=root, env=env, check=True)
    worker = subprocess.Popen([sys.executable, "-m", "app.automation_worker", "--poll-seconds", "1"],
                              cwd=root, env=env)
    try:
        subprocess.run([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8765"],
                       cwd=root, env=env, check=True)
    finally:
        worker.terminate()
        worker.wait(timeout=15)
