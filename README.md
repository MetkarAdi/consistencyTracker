# Consistency OS

The homepage is the conversational workspace. The dashboard remains available at
`/dashboard`, and the individual workspace pages remain available from the sidebar.
Conversation history, extracted attachment text and pending proposals are stored
in the configured database. Run `python -m alembic upgrade head` from `backend`
to apply migration 0013 before starting the updated application.

Configure Groq or Gemini using the existing backend environment variables.
Chat can attach PDF, DOCX, TXT and image files up to 20 MiB each. Scanned pages
and images require the Tesseract executable on the backend host. Proposals must
be validated and explicitly approved before records are created or plans activated.
The assistant can propose prerequisite subjects, topics, equipment and exercises
for approval before continuing a study or fitness plan.

## AI orchestration

The homepage routes requests through the supervisor and only the selected
academic, fitness, office and planning specialists. Their capabilities are
available at `GET /ai/agents`. Specialists receive bounded, read-only context
and return structured proposals. The supervisor selects existing validated
proposals, deduplicates overlapping actions and reports scheduling conflicts.
Domain writes occur through the existing explicit approval flow. Scheduling
uses CP-SAT and plan constraints use the existing domain validators.

The provider router uses the existing Groq and Gemini keys. Set `GROQ_MODEL`
and `GEMINI_MODEL` to override the default model names. For multiple models,
set `AI_MODELS` to a JSON array in the backend environment, for example

```json
[
  {"provider":"groq","name":"your-groq-model","tier":2,"cost":0.6,"latency":1,"structured":true},
  {"provider":"gemini","name":"your-gemini-model","tier":2,"cost":0.3,"latency":2,"structured":true}
]
```

Optional `tasks` limits a model to named tasks such as `agent_route`,
`agent_report` or `agent_supervise`. `max_prompt_chars` bounds input size.
The router skips incompatible models and tries the next candidate on provider,
schema or proposal-validation failures. Cost and latency are relative estimates
used for ordering. Agent calls are synchronous, so allow sufficient request time
on the hosting platform.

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

Open University, choose a document and select Extract.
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
The app uses a single personal workspace automatically. This does not provide authentication. Use only in a trusted local development environment.

Backend tests use simulated AI and OCR responses. Run `python -m pytest -q` from backend.
From frontend, run `npx tsc --noEmit` and `npm run build`.

## Academic and fitness planning

Run `alembic upgrade head` in the backend after updating dependencies. University and
Fitness include planning, progress logging and version history. Create topics, exams,
exercises and equipment in the existing record editor first. Configure Groq or Gemini
to generate drafts. Set availability or training dates, and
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
require review. The personal workspace is not an authentication mechanism.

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

The Analytics workspace uses responsive Recharts visualizations with inclusive
date filters, daily, weekly and monthly grouping, and an equal-length preceding
period comparison. Chart data tables are available under each chart. It shows
approved schedule time versus recorded actuals, study by subject and topic,
training days, recorded load volume and exercise progression, consistency,
goal and milestone completions, and approved postponement history.

Recorded actual schedule time is distinct from activity logs. Unlogged ended
blocks may have been completed. A postponement is a later placement in an
approved child schedule or an explicit deferred task status change. Study records are matched by topic and day, preferring
detailed planning records over legacy sessions and synced logs. Fitness volume
uses recorded repetitions times external load and excludes sets without load.
Consistency counts elapsed days with recorded activity or a completed block.
Goal progress shown is the current snapshot, while completion counts use
approved change dates.

Weekly reports compare equal elapsed portions of adjacent weeks. AI can rank
verified findings and recommendations by ID. The application supplies all
numbers and explanatory text from stored data. Provider failure falls back to
the same rule-based evidence. Reports are saved for review and never alter plans.

Open Dashboard for today's approved schedule, open office tasks, study priorities,
exams within 30 days, upcoming approved workouts and pending proposals. Analytics
supports weekly and monthly periods, six-period trends, and weekly review proposals.
Both pages use the personal workspace automatically.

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

## Optional progression

Enable progression in **Progression**. It starts off and does not award XP for
visits, messages or other app usage. Dashboard and Analytics show a compact
summary when enabled. The full page includes separate academic, fitness and
professional tracks, achievements, milestones, personal bests and recent XP history.

Scoring starts on the local day of opt-in. Study and professional learning earn
20 XP for 20 minutes or 30 XP for 45 minutes in a day. A training day earns
30 XP, up to two completed office tasks per day earn 20 XP each, approved goal
milestones earn 15 XP and completed goals earn 40 XP. Daily activity across
overlapping logs uses the largest source total to reduce double counting.
Level requirements increase by 100 XP per level. Streaks count active days and
allow one skipped day per rolling seven days. Past bests and XP remain when
progression is paused. Paused days do not earn XP. Records and settings use
local dates, so changes made on the same day share that day's eligibility.
Corrections to source records can adjust credits and achievements.

Weekly challenges are generated on request using Groq or Gemini with aggregate
activity and bounded targets. If providers are unavailable, a clearly labeled
rule-based set is offered. Accept each challenge explicitly. Completion earns
20 XP once, using eligible activity from the acceptance day onward. Challenges
never change plans or schedules. The timezone is fixed after first opt-in to
keep historical day boundaries consistent.

Apply migration 0016 with `python -m alembic upgrade head` from `backend`.

## Background automations

Open **Automations** to create and manage morning briefings, evening check-ins,
weekly reviews and monitoring jobs. Jobs start paused unless explicitly enabled.
Configure the timezone, schedule, monitoring checks and thresholds. The inbox
shows evidence, recommendations and reviewable task proposals.

Observe reports findings. Recommend also provides advice. Execute offers a
planning task for individual approval. No automation edits goals, commitments
or schedules. Dismissing a notice does not modify the underlying records.
Missing logs are treated as possible gaps, and goal stalls require an observed
unchanged progress value over the configured period.

The worker runs separately from the API and browser. From `backend`, after
installing dependencies and applying `python -m alembic upgrade head`, run
`python -m app.automation_worker` with the same database environment as the
API. Use `--once` to process currently due jobs and exit. Polling defaults to
15 seconds and can be adjusted with `--poll-seconds`. The worker persists
leases, run history and deduplicated notices. Failed jobs retry with bounded
backoff. After downtime, a missed schedule is coalesced into one run.

For a persistent Windows worker, run
`backend/scripts/install_automation_task.ps1` as the workspace user after
creating the backend virtual environment. It registers a per-user task at
logon and restarts it on failure. Logs rotate in the backend directory.
For Linux, adapt `backend/scripts/consistency-automation.service.example`
to the deployment paths and environment and run it under a service manager.
The worker must be deployed and kept running for notifications to arrive.
Notifications are stored in the in-app inbox. Device push and email delivery
are not configured.

## Personal context and goals

Open **Personal context** to inspect and edit routines, preferences, commitments,
constraints, priorities and decisions. Records are marked confirmed, inferred or
unknown. Changes are staged for review, and confirming a fact requires an
additional explicit confirmation. Archived records can be restored by editing
and approving them. Matching records and stale revisions are rejected.

Goals include reasons, deadlines, priorities, milestones and links to existing
Office, University, Fitness and planning records. Progress can be calculated
from milestones, compatible linked records, or a manually entered percentage.
Marking a goal complete requires 100% progress at approval time. Linked progress
is recalculated from current records when viewed.

The chat can propose context and goal changes through the same approval flow.
Structured conversation memory retains recent intents, inferred details, open
questions and proposal references. Inspect and edit it in the Memory tab.
Memory edits do not promote inferences into confirmed facts.

Apply migration 0014 with `python -m alembic upgrade head` from the backend
directory before starting the updated application. The migration adds new
tables and leaves existing records intact.

## Activity centre and daily command centre

Open **AI activity centre** from the sidebar or mobile More menu to review
specialist analyses, approvals, patterns, recommendations, automation runs and
change history. Changes show their source, reason and before/after values.
Supported record and note changes can be undone after confirmation. Undo
checks the current record and active dependencies and refuses conflicting
reversions. Approved plans, goals, facts and other complex changes require
their existing review workflows.

The top bar provides **Quick add**, workspace search (Ctrl+K or Cmd+K), and
notifications. Quick-add goals are staged for approval in Personal context.
Notifications can be dismissed, restored or snoozed without deciding the
underlying proposal. The Dashboard supports reordering and hiding widgets
with settings saved to the workspace.

Before starting the updated application, back up the database and run
`python -m alembic upgrade head` from the backend directory. Migration 0017
adds the ledger and workspace preferences and imports existing record
revisions as read-only history with unknown authorship. Undo is available
only for changes recorded with sufficient snapshots after the migration.

## Environment file

Copy `.env.example` to `.env` in the project root. Set `DATABASE_URL` to
your Neon PostgreSQL connection string for cloud storage, or keep SQLite for
local development. `BACKEND_URL` points the frontend to FastAPI.
Set `GROQ_API_KEY` and/or `GEMINI_API_KEY` for AI features.

New optional document originals are stored in the database after approval.
Migration 0011 preserves legacy external references without copying files.
The Supabase scaffold is no longer used by the application. Do not delete
the hosted bucket until its contents have been checked.
