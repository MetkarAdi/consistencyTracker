"""Run independently of the web server with python -m app.automation_worker."""
import argparse
import logging
from logging.handlers import RotatingFileHandler
import signal
import threading
import time
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import select, update, or_
from app.db import SessionLocal
from app.models import Automation, AutomationRun, AutomationNotice
from app.automation import UTC, AutomationConfig, detect, next_time
from app.work_queue import run_one, cleanup_uploads
from app.request_errors import configure_logging

log = logging.getLogger(__name__)

def claim(factory, now):
    token = str(uuid4())
    eligible = (Automation.enabled.is_(True), Automation.next_run_at <= now,
                or_(Automation.lease_until.is_(None), Automation.lease_until <= now))
    with factory.begin() as db:
        ids = list(db.scalars(select(Automation.id).where(*eligible).order_by(Automation.next_run_at).limit(20)))
        for id in ids:
            result = db.execute(update(Automation).where(Automation.id == id, *eligible)
                .values(lease_token=token, lease_until=now + timedelta(minutes=5)))
            if result.rowcount == 1:
                return id, token
    return None

def process(factory, id, token, now):
    try:
        with factory.begin() as db:
            job = db.scalar(select(Automation).where(Automation.id == id).with_for_update())
            if not job or not job.enabled or job.lease_token != token:
                return
            notices, state = detect(db, job, now)
            existing = set(db.scalars(select(AutomationNotice.fingerprint).where(AutomationNotice.automation_id == id)))
            count = 0
            for notice in notices:
                if notice["fingerprint"] in existing:
                    continue
                db.add(AutomationNotice(user_id=job.user_id, automation_id=id, state="unread", **notice))
                existing.add(notice["fingerprint"])
                count += 1
            scheduled = job.next_run_at
            db.add(AutomationRun(automation_id=id, scheduled_at=scheduled, finished_at=now, notification_count=count))
            job.state = state
            job.next_run_at = next_time(job.kind, AutomationConfig.model_validate(job.config), now)
            job.lease_token = job.lease_until = None
            job.failures, job.last_error = 0, None
    except Exception:
        log.exception("Automation %s failed", id)
        with factory.begin() as db:
            job = db.scalar(select(Automation).where(Automation.id == id).with_for_update())
            if job and job.lease_token == token:
                job.failures += 1
                job.last_error = "Job failed. Check worker logs for details."
                job.next_run_at = now + timedelta(seconds=min(3600, 30 * 2 ** min(job.failures - 1, 7)))
                job.lease_token = job.lease_until = None

def tick(factory=SessionLocal):
    item = claim(factory, datetime.now(UTC))
    if not item:
        return False
    process(factory, *item, datetime.now(UTC))
    return True

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Process currently due jobs and exit")
    parser.add_argument("--poll-seconds", type=float, default=15)
    parser.add_argument("--log-file", help="Write rotating worker logs to this path")
    args = parser.parse_args()
    handler = RotatingFileHandler(args.log_file, maxBytes=5_000_000, backupCount=3, encoding="utf-8") if args.log_file else logging.StreamHandler()
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s %(message)s")
    configure_logging()
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    if args.once:
        cleanup_uploads()
        tick()
        run_one()
        return

    def schedule_loop():
        # Long AI and OCR jobs must not delay scheduled monitoring.
        while not stop.is_set():
            try:
                if tick():
                    continue
            except Exception:
                log.exception("Automation polling failed")
            stop.wait(max(1, args.poll_seconds))

    scheduler = threading.Thread(target=schedule_loop, name="automation-poller", daemon=True)
    scheduler.start()
    last_cleanup = 0.0
    try:
        while not stop.is_set():
            try:
                if time.monotonic() - last_cleanup >= 3600 or last_cleanup == 0:
                    cleanup_uploads()
                    last_cleanup = time.monotonic()
                if run_one():
                    continue
            except Exception:
                log.exception("Work queue polling failed")
            stop.wait(min(3, max(1, args.poll_seconds)))
    finally:
        stop.set()
        scheduler.join(timeout=5)

if __name__ == "__main__":
    main()
