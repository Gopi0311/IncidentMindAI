# IncidentMind AI – Environment Variables Reference

All values below use placeholders. Never commit real credentials or `.env` files.

## Backend (`backend/.env` / Render Environment)

| Variable | Required | Default / Example | Description |
|---|---|---|---|
| `FLASK_ENV` | Yes | `production` | Flask environment mode |
| `FLASK_DEBUG` | Yes | `0` | Must be `0` in production |
| `SECRET_KEY` | Yes | `<64-char-hex-secret>` | Flask session/signing secret |
| `TRUST_PROXY_HEADERS` | Yes | `1` | Enables `ProxyFix` behind reverse proxy |
| `DATABASE_URL` | Prod | `postgresql://<user>:<pass>@<host>:6543/postgres` | PostgreSQL URI (falls back to local SQLite when unset) |
| `CORS_ORIGINS` | Yes | `https://<your-app>.vercel.app` | Comma-separated allowed frontend origins |
| `SUPABASE_URL` | Yes | `https://<project-ref>.supabase.co` | Supabase project URL |
| `SUPABASE_JWKS_URL` | Optional | `https://<project-ref>.supabase.co/auth/v1/.well-known/jwks.json` | Derived from `SUPABASE_URL` if unset |
| `SUPABASE_JWT_SECRET` | Optional | `<jwt-secret>` | Optional HS256 fallback secret |
| `SUPABASE_JWT_AUDIENCE` | Yes | `authenticated` | Expected JWT `aud` claim |
| `RATELIMIT_ENABLED` | Yes | `1` | Enables Flask-Limiter |
| `RATELIMIT_STORAGE_URI` | Prod | `redis://<host>:6379/1` | Use Redis in multi-worker production (`memory://` for single-process dev) |
| `RATELIMIT_DEFAULT` | Optional | `120 per minute` | Default API rate limit |
| `RATELIMIT_INVESTIGATE` | Optional | `10 per minute` | AI investigation rate limit |
| `RATELIMIT_RESOLVE` | Optional | `20 per minute` | Resolution submission rate limit |
| `RATELIMIT_MEMORY_RECALL` | Optional | `20 per minute` | Memory recall rate limit |
| `RATELIMIT_TELEMETRY` | Optional | `60 per minute` | Telemetry ingestion rate limit |
| `RATELIMIT_HEALTH_PROBE` | Optional | `10 per minute` | Deep health probe rate limit |
| `GROQ_API_KEY` | Yes | `<groq-api-key>` | Groq API credential |
| `GROQ_MODEL` | Optional | `openai/gpt-oss-120b` | Primary Groq model |
| `GROQ_FALLBACK_MODEL` | Optional | `openai/gpt-oss-20b` | Fallback Groq model |
| `GROQ_TIMEOUT_SECONDS` | Optional | `30` | Groq request timeout |
| `HINDSIGHT_API_KEY` | Yes | `<hindsight-api-key>` | Hindsight Cloud API credential |
| `HINDSIGHT_BASE_URL` | Optional | `https://api.hindsight.ai` | Hindsight Cloud base URL |
| `HINDSIGHT_BANK_ID` | Optional | `incidentmind-incidents` | Default Hindsight bank prefix/fallback |
| `HINDSIGHT_TIMEOUT_SECONDS` | Optional | `15` | Hindsight request timeout |
| `REDIS_URL` | Prod | `redis://<host>:6379/0` | Redis URL for broker/health checks |
| `CELERY_BROKER_URL` | Prod | `redis://<host>:6379/0` | Celery broker URL |
| `CELERY_RESULT_BACKEND` | Prod | `redis://<host>:6379/0` | Celery result backend URL |
| `CELERY_TASK_ALWAYS_EAGER` | Prod | `0` | Must be `0` in production |
| `CELERY_TASK_SOFT_TIME_LIMIT` | Optional | `150` | Celery soft task timeout (seconds) |
| `CELERY_TASK_TIME_LIMIT` | Optional | `180` | Celery hard task timeout (seconds) |

## Frontend (`frontend/.env` / Vercel Environment)

| Variable | Required | Example | Description |
|---|---|---|---|
| `VITE_API_BASE_URL` | Yes | `https://<your-backend>.onrender.com/api` | Backend API base URL |
| `VITE_SUPABASE_URL` | Yes | `https://<project-ref>.supabase.co` | Public Supabase project URL |
| `VITE_SUPABASE_ANON_KEY` | Yes | `<supabase-anon-public-key>` | Public Supabase anon key (never use `service_role`) |
