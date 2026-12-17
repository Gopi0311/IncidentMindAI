# IncidentMind AI — Deployment Guide & Readiness Checklist

**Target Stack:** Vercel (Frontend) · Render (Backend) · Supabase PostgreSQL & Auth · Groq (AI Inference) · Hindsight Cloud (Memory)

---

## 1. Security, Auth & Deployment Components

| Component | File | Purpose |
| :--- | :--- | :--- |
| **Supabase JWT Verification** | [`backend/app/services/auth_service.py`](../backend/app/services/auth_service.py) | Verifies Supabase JWTs (`RS256`/`ES256` via JWKS or legacy `HS256`), validates `exp`/`aud`/`iss`/`sub`, rejects missing/invalid/expired tokens with HTTP `401` |
| **Auth Routes** | [`backend/app/routes/auth.py`](../backend/app/routes/auth.py) | `GET /api/auth/me` returning verified user claims |
| **Rate Limiting** | [`backend/app/extensions.py`](../backend/app/extensions.py), [`backend/app/routes/incidents.py`](../backend/app/routes/incidents.py), [`backend/app/routes/health.py`](../backend/app/routes/health.py) | `Flask-Limiter` with env-configurable limits (`RATELIMIT_INVESTIGATE`, `RATELIMIT_RESOLVE`, `RATELIMIT_HEALTH_PROBE`, `RATELIMIT_DEFAULT`) returning HTTP `429` |
| **Frontend Auth & Session** | [`frontend/src/lib/supabase.ts`](../frontend/src/lib/supabase.ts), [`frontend/src/context/AuthContext.tsx`](../frontend/src/context/AuthContext.tsx), [`frontend/src/components/auth/ProtectedRoute.tsx`](../frontend/src/components/auth/ProtectedRoute.tsx) | Registration, login, logout, session refresh, and protected dashboard routes (uses public `VITE_SUPABASE_ANON_KEY` only—never service-role keys) |
| **Token-Aware API Client** | [`frontend/src/api/client.ts`](../frontend/src/api/client.ts) | Attaches `Authorization: Bearer <access_token>` to protected calls and refreshes/signs out on `401` |
| **Backend WSGI & Postgres** | [`backend/wsgi.py`](../backend/wsgi.py), [`backend/app/config.py`](../backend/app/config.py), [`backend/requirements.txt`](../backend/requirements.txt) | Gunicorn entrypoint, `psycopg2-binary`, `postgres://` → `postgresql://` normalization, local SQLite fallback preserved |
| **Render & Vercel Configs** | [`render.yaml`](../render.yaml), [`frontend/vercel.json`](../frontend/vercel.json) | Render web service + `/api/health` check; Vercel Vite build + SPA rewrite |

---

## 2. Step-by-Step Deployment Procedure (Not Executed Yet)

### Step A — Configure Supabase (Database + Auth)
1. Create a project in **Supabase**.
2. Copy the PostgreSQL connection string (`postgresql://...`) for `DATABASE_URL`.
3. Under **Authentication → URL Configuration**:
   * Set **Site URL** to `https://<your-vercel-app>.vercel.app`.
   * Add `http://localhost:5173/**` and `https://<your-vercel-app>.vercel.app/**` to **Redirect URLs**.
4. Under **Project Settings → API / Data API**:
   * Copy **Project URL** (`VITE_SUPABASE_URL` / `SUPABASE_URL`) and **anon public key** (`VITE_SUPABASE_ANON_KEY`).
   * **NEVER** place `service_role` keys in `frontend/.env` or Vercel environment variables.

### Step B — Deploy Backend to Render
1. Initialize Git at the repo root and push to GitHub (verify `.env` and `*.db` are ignored).
2. Deploy via [`render.yaml`](../render.yaml) (or Web Service with Root Directory `backend`, Build `pip install -r requirements.txt`, Start `gunicorn --bind 0.0.0.0:$PORT --workers 2 --timeout 90 wsgi:app`).
3. Set required Render secret/environment variables:
   * `FLASK_ENV=production`, `FLASK_DEBUG=0`, `TRUST_PROXY_HEADERS=1`
   * `SECRET_KEY=<random-64-char-hex-secret>`
   * `DATABASE_URL=<supabase-postgresql-uri>`
   * `CORS_ORIGINS=https://<your-vercel-app>.vercel.app`
   * `SUPABASE_URL=https://<your-project-ref>.supabase.co`
   * `SUPABASE_JWT_AUDIENCE=authenticated` *(and `SUPABASE_JWT_SECRET` only if your Supabase project uses legacy HS256 instead of JWKS)*
   * `GROQ_API_KEY=<rotated-groq-key>`, `GROQ_MODEL=openai/gpt-oss-120b`
   * `HINDSIGHT_API_KEY=<rotated-hindsight-key>`, `HINDSIGHT_BASE_URL=https://api.hindsight.ai`, `HINDSIGHT_BANK_ID=incidentmind-incidents`
   * Optional rate-limit overrides: `RATELIMIT_INVESTIGATE`, `RATELIMIT_RESOLVE`, `RATELIMIT_HEALTH_PROBE`, `RATELIMIT_DEFAULT`.

### Step C — Deploy Frontend to Vercel
1. Import the GitHub repository into **Vercel** with **Root Directory** = `frontend`.
2. Set Vercel environment variables:
   * `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api`
   * `VITE_SUPABASE_URL=https://<your-project-ref>.supabase.co`
   * `VITE_SUPABASE_ANON_KEY=<supabase-anon-public-key>`
3. Deploy and verify registration, login, protected dashboard routes, AI investigation, resolution retention, and sign out.

---

## 3. Remaining Production Notes & Considerations

| Severity | Item | Details & Recommended Action |
| :--- | :--- | :--- |
| **High** | **Rotate Dev Keys** | Rotate the Groq and Hindsight keys shared in development chat before deploying to Render. |
| **High** | **Git Not Initialized** | Initialize Git at the repo root and confirm `git status` excludes `backend/.env`, `frontend/.env`, and `backend/instance/*.db`. |
| **Medium** | **Multi-Worker Rate Limit Storage** | `RATELIMIT_STORAGE_URI=memory://` enforces limits per Gunicorn worker. Configure a Redis URI (`RATELIMIT_STORAGE_URI=redis://...`) for shared rate limiting across multiple workers/instances. |
| **Medium** | **Role-Based Access Control (RBAC)** | All authenticated Supabase users share access to incident records; add per-org/role authorization if multi-tenant isolation is needed later. |
| **Medium** | **No Alembic Migrations** | Schema changes after initial `db.create_all()` require adding `Flask-Migrate` / `Alembic`. |
| **Medium** | **Concurrent `incident_key` Allocation** | Replace Python max-suffix lookup with a PostgreSQL sequence under heavy concurrent incident creation. |
