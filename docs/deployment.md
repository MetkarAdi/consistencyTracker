# Deployment on Vercel, Render and Neon

The frontend runs on Vercel, the API and background worker on Render, and persistent application data in Neon PostgreSQL. Supabase Storage is an optional destination for approved document originals. The default remains database storage. The current application has no complete authentication integration and must not be exposed as a public multi-user service until that work has been completed and independently reviewed.

## Render

Use the existing web service with `backend` as its root and `backend/Dockerfile` as its image definition. The image includes Tesseract for scanned documents. The web process listens on Render's `PORT`. Use a separate Render Background Worker with the same image and `python -m app.automation_worker` as its command. Both need the same `DATABASE_URL` and relevant AI and storage configuration. The worker handles scheduled automation and queued interactive work. No Redis service is required.

`docs/render-blueprint.example.yaml` shows the service settings. Adapt them to existing services to avoid creating duplicates. Run `python -m alembic upgrade head` before starting the new release. Use the web service pre-deploy command where supported, or run the migration as a separate release step before deploying the worker and web service. `MIGRATION_DATABASE_URL` can select a direct Neon connection independently of the pooled application URL. Migration 0018 adds durable queue and upload tables without removing existing records. Back up the database before applying migrations.

Jobs are persisted in PostgreSQL. Uploaded files are divided into parts for transport through the frontend and assembled by the worker. Staging data is cleaned up after 24 hours when no job is active. OCR uses temporary scratch space only during processing. Interrupted jobs are not automatically replayed because a domain change may already have been committed. Check the workspace before retrying an interrupted operation.

## Vercel

Set the project root to `frontend` and use the Next.js build command `npm run build`. Set `BACKEND_URL` to the deployed Render API base URL for the production build. The `/api/backend` rewrite forwards requests to that service. The frontend polls durable jobs for long operations, so AI and OCR work does not need to finish within a Vercel request. Rebuild after changing the backend URL.

## Storage and providers

Configure `GROQ_API_KEY` and/or `GEMINI_API_KEY` for the AI features used. For Supabase originals, create the intended persistent bucket and set `DOCUMENT_STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` and `SUPABASE_STORAGE_BUCKET` on both Render services. Existing database-stored originals remain readable. With `DOCUMENT_STORAGE_BACKEND=database`, new originals stay in PostgreSQL.

## Verification

Build the frontend with `npm run build` and test the deployed frontend against the API and `/health/database`. Confirm that the worker processes a queued request and a scheduled automation, and verify document upload and retrieval against the configured storage destination. Live provider, hosting and authentication verification requires the corresponding deployed services and accounts. The local test suite uses isolated databases and does not establish deployment success.
