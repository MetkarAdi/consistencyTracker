# Production compatibility audit

## Verified locally

- The Next.js production build completed with the production environment flag and a test backend URL.
- A production Next.js server forwarded database health, conversation creation, a chunked upload and a queued attachment through the backend rewrite. The separate worker completed the job and the attachment persisted in the isolated database.
- The backend test suite passed. Browser tests exercised desktop and Android layouts. Two failures in the first browser run were corrected and the affected tests passed on rerun.
- Migration 0018 generated PostgreSQL SQL offline and was applied to isolated SQLite test databases. A later follow-up applied it to the configured Neon database after a verified backup. Existing table row counts were unchanged.
- The Supabase storage adapter passed mocked tests. Live storage and AI provider calls were not verified.

## Changes

- Added a PostgreSQL-backed job queue and staged uploads. The existing worker now processes long AI and document operations independently of scheduled monitoring. The frontend polls for results and uses small upload parts.
- Added an optional Supabase original-document storage adapter. Database storage remains the default and existing originals remain readable.
- Added a Render Docker image definition with OCR dependencies and an example web and worker blueprint. The example is intended for adaptation to existing services.
- Added database pool settings, an optional migration connection URL and a Render guard against SQLite. The production frontend build requires a backend URL.
- Bounded individual OCR calls and fixed quick-add hydration and dialog reopening issues found during browser testing.

## Missing infrastructure and verification

- No live Vercel or Render deployment was performed. Docker was unavailable locally, so the image build was not verified.
- No live Supabase bucket or provider credentials were available for verification. The existing application does not have a complete Supabase Auth integration. Authentication, JWT verification, CORS and security configuration were outside the scope of this audit and remain unverified. Do not expose the current application as a public multi-user service.
- Queue processing requires an always-running Render Background Worker. No Redis service is needed for this implementation. Confirm the deployed services use the migrated database.
- The application uses polling for notifications and job status. No WebSocket service was added. Interrupted jobs require a workspace check before manual retry.

## Deployment steps

1. Complete and independently review the missing authentication and security work before public exposure.
2. Back up Neon and run `python -m alembic upgrade head` as a release step before starting new services. The configured database is now at 0018.
3. Adapt `render-blueprint.example.yaml` to the existing Render web service and worker. Verify the image build and worker startup on Render.
4. Configure the intended storage destination and AI providers on both services. Verify a real document upload and retrieval and a provider request.
5. Set the Vercel frontend root to `frontend` and build with the deployed Render URL as `BACKEND_URL`. Verify health, a queued job and a scheduled automation through the deployed frontend.
