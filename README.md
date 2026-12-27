# Consistency OS

A modular Next.js and FastAPI workspace for planning, activity tracking and analytics. See [deployment and PWA notes](docs/deployment.md) for setup and current limitations.

## Local setup

From `frontend`, copy `.env.example` to `.env.local`, run `npm install`, then `npm run dev`. Open http://localhost:3000.

From `backend`, create a Python virtual environment with `python -m venv .venv`. On Windows run `.venv\Scripts\python -m pip install -r requirements.txt`, copy `.env.example` to `.env`, then run `.venv\Scripts\python -m alembic upgrade head` and `.venv\Scripts\python -m uvicorn app.main:app --reload`. The example uses local SQLite for development. Set `DATABASE_URL` to the Neon PostgreSQL connection URL for Neon deployments.

## Checks

Run `npm run typecheck` and `npm run build` in frontend. Run `python -m pytest` in backend using the virtual environment.

## Deployment

Deploy frontend to Vercel with `BACKEND_URL` set to the backend origin. Deploy backend to a Python hosting service using `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Run Alembic migrations against the configured database before serving traffic. Configure Neon connectivity through `DATABASE_URL`.

The PWA includes a service worker, offline activity logging, an IndexedDB outbox and reminder synchronization. New optional document originals are stored in the configured database. Groq and Gemini are available through the backend AI interface.

## Records and history

The section editors provide create, list, edit and archive operations. Settings includes user records. Each domain record references a user and relevant parent records. The API exposes resource schemas at `GET /records/metadata` and OpenAPI documentation at `/docs`. Records are archived on deletion and changes produce revision snapshots.

Create plans as drafts. Approve a draft with `POST /records/plan-approval/{id}`. Approved plans and their schedule blocks cannot be edited or archived. Create a new draft with a parent version ID to preserve the approved version.

**Local development only.** User IDs currently represent data relationships. Authenticated ownership enforcement is not implemented, and the API can access records across users. Do not deploy this version with personal data. Authentication and ownership enforcement are not implemented.

The backend tests exercise CRUD and parent references for every resource, invalid inputs, and approved plan immutability using an isolated SQLite database.

## AI proposals

Set `GROQ_API_KEY` or `GEMINI_API_KEY` in the backend environment. Call
`POST /ai/proposals` with a task, instruction and optional context object. The
response contains a validated proposal and provider attempts. No domain records
are changed. Apply accepted changes explicitly using the normal record editor.
Attempt metadata is recorded in `ai_usage`.

Routing uses configured model capability tiers and relative cost and latency
estimates. Failed requests or invalid structured responses fall back to the next
configured provider. Provider availability is determined by configured keys and
request results. Review model names and estimates for your deployment.

Context filtering currently accepts explicitly supplied records by task. Automatic
database retrieval of personal context awaits authenticated ownership enforcement.
The AI tests use mocked providers and do not verify live API credentials.

## Academic document review

Open University, select an existing workspace user ID, choose a document and select Extract.
Supported formats are PDF, DOCX, UTF-8 TXT, PNG, JPEG, WebP and TIFF, up to 20 MiB.
The browser displays upload progress followed by a processing status. Review and edit the
proposed subjects, units, topics, exams, marks and weightage before checking the approval box
and saving. Extraction sends document text to a configured Groq or Gemini provider.
No academic records are created during extraction.

Install Tesseract OCR separately and ensure the `tesseract` executable is on PATH for images
and scanned PDF pages. Text PDFs and DOCX files do not require OCR. Configure at least one
AI provider in the backend environment as described above. Run `alembic upgrade head`
after updating the backend dependencies.

Approved imports retain the full reviewed structure and assessment metadata. Subjects and
topics are also created in the academic tables. Exams are created when their dates are
YYYY-MM-DD; other date labels remain in the approved import and produce a warning.
A repeated file is detected against previously approved imports for the selected user.

Optionally retain the original file in the configured database when approving an import.
Existing external storage references are preserved but are not copied automatically.
A file retrieval interface is not implemented.
The workspace user selector follows the existing local prototype and is not an authentication
boundary. Use only in a trusted local development environment.

Backend tests use simulated AI and OCR responses. Run `python -m pytest -q` from backend.
From frontend, run `npx tsc --noEmit` and `npm run build`.

## Academic and fitness planning

Run `alembic upgrade head` in the backend after updating dependencies. University and
Fitness include planning, progress logging and version history. Create topics, exams,
exercises and equipment in the existing record editor first. Configure Groq or Gemini
to generate drafts. Select a workspace user, set availability or training dates, and
review permitted exercises and restrictions for fitness.

Generation and edits create drafts. Edit the proposal JSON and save it as a new version,
then explicitly approve the saved version to activate it. Previous versions remain
available. To adapt a plan, select a version and generate an adaptation using current
progress and the selected version as context. No AI output activates a plan automatically.

Study blocks distinguish learning, confidence, practice and revision. Daily time
limits and exam deadlines are validated. Fitness plans use permitted exercise IDs,
rest days, conservative set/time limits, recorded exertion and recovery. External
load progression is capped and requires two well-tolerated recorded sessions.
These checks cannot establish medical suitability. Review exercises against individual
limitations with a qualified professional when appropriate, and stop if pain occurs.

Planning tests use simulated AI responses. Live provider output and real-world suitability
require review. The existing workspace user selector is intended for local development.

## Scheduling engine

Run `pip install -r requirements.txt` and `alembic upgrade head` from the backend.
Open Planner to import existing commitments, availability, planning tasks and approved
study/workout plans. Review imported categories, estimated workout durations and deadlines.
The import is a suggestion and does not activate anything.

Edit the horizon, availability, tasks, fixed times, permitted and preferred windows,
priorities and recovery buffers. Fixed commitments remain locked unless their IDs are
explicitly permitted to move. Five-minute local time increments are required. Horizons
can span up to 14 days and cannot cross a daylight-saving transition. Availability
weekdays use Monday = 0. Use a fixed rest item or a task recovery buffer to reserve rest.

CP-SAT enforces time windows, deadlines, non-overlap, recovery buffers and daily flexible
workload limits. Optional tasks may be deferred. Required conflicts return an error.
AI prioritization is opt-in and may adjust a task's priority by at most one level for
solver scoring. Provider failure falls back to supplied priorities. AI never assigns times.

Review the calendar or agenda, edit placements and save a new draft. Approve or reject
explicitly. Only approved schedules are active. Record cumulative actual minutes for
an approved item and replan from a local time within the horizon. Replanning removes
completed flexible tasks and reduces remaining durations using the latest actual entry.
Previous versions remain available.

The solver has an eight-second search limit and may return a feasible solution without
proving optimality. Scheduling tests run with `python -m pytest -q`. AI provider tests
use simulated responses.

## Dashboard and analytics

Open Dashboard for today's approved schedule, open office tasks, study priorities,
exams within 30 days, upcoming approved workouts and pending proposals. Analytics
supports weekly and monthly periods, six-period trends, and weekly review proposals.
Select the workspace user ID at the top of either page.

Run the backend migration `alembic upgrade head` after installing requirements.
Weekly reviews calculate a statistics snapshot in Python. AI can rank only the
precomputed suggestions. If a provider fails or returns unknown IDs, the review
uses the rule-based suggestions. Review selections can be edited, approved or rejected.
Approval records the decision and suggestions. Apply any schedule or training changes
through their separate proposal and approval workflows.

### Metric definitions

- Office time sums office activity logs. Office learning time uses activity events
  with kind `office_learning` attached to daily logs.
- Study time uses detailed planning events and legacy study sessions. When both
  exist for the same topic and date, detailed events take precedence. Topic coverage
  counts distinct topics touched in the period against currently active topics.
- Practice sessions and legacy practice records are shown separately.
- Gym attendance uses explicit fitness events. Legacy workouts are shown separately.
  Their sets contribute to volume only on days without detailed fitness events.
- Volume sums recorded repetitions times external load. Sets without a load are
  counted separately. Progression compares the maximum recorded load on the first
  and last recorded days per exercise in the selected period.
- Planned activities use approved schedule versions, excluding rest blocks.
  A block whose end has passed without a completion record is marked missed or
  unlogged. Schedule completion rate uses completed and ended-uncompleted blocks.
- Consistency is the share of elapsed calendar days with recorded activity.
  It does not treat missing logs as proof of inactivity. Weekly comparisons use
  the same number of elapsed days in the preceding week.

Dates are interpreted in the browser's time zone. Legacy timestamps without offsets
are treated as local wall times. Statistics depend on the completeness of the logs.

## Environment file

Copy `.env.example` to `.env` in the project root. Set `DATABASE_URL` to
your Neon PostgreSQL connection string for cloud storage, or keep SQLite for
local development. `BACKEND_URL` points the frontend to FastAPI.
Set `GROQ_API_KEY` and/or `GEMINI_API_KEY` for AI features.

New optional document originals are stored in the database after approval.
Migration 0011 preserves legacy external references without copying files.
The Supabase scaffold is no longer used by the application. Do not delete
the hosted bucket until its contents have been checked.
