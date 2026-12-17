# IncidentMind AI – Hackathon Q&A & Judge Checklist

## Judge Questions & Suggested Answers

1. **Q: Could the AI accidentally run a destructive command in production?**
   - **A**: No. `RemediationAgent` only produces ranked recommendations with `requires_approval: true`, and `RemediationApproval.to_dict()` explicitly sets `auto_executable: false`. All actions require human review in the Approval Center.

2. **Q: How do you prevent AI hallucinations from poisoning future memory?**
   - **A**: `VerificationAgent` enforces `human_verification_required: true` and `auto_verified: false`. Only resolutions explicitly verified by an engineer (`engineer_verified: true`) are retained in Hindsight Cloud—never unverified AI hypotheses or raw logs.

3. **Q: How is multi-tenant data isolated across organizations?**
   - **A**: Every database model (`Incident`, `Investigation`, `RemediationApproval`, `IncidentComment`, `InAppNotification`, `AuditLog`, etc.) is scoped by `organization_id`, every endpoint enforces RBAC (`admin`, `engineer`, `viewer`), and each organization has an isolated `hindsight_bank_id` with cross-org fallback blocked.

4. **Q: What happens if Groq, Hindsight Cloud, or Redis fails during an incident?**
   - **A**: `MemoryAgent` degrades gracefully so investigation continues without historical memory (`warnings` explains the gap). `groq_service` enforces prompt token budgets, retries HTTP 413 with a compacted prompt, and falls back from `openai/gpt-oss-120b` to `openai/gpt-oss-20b`. `verify_redis_broker_available()` fails fast with a clear `ProviderUnavailableError` when Redis is down.

5. **Q: How do you prevent leaking API keys or customer secrets to the LLM?**
   - **A**: `app/utils/sanitizer.py` redacts JWTs, API keys, passwords, and private keys and neutralizes prompt-injection delimiters before data is sent to Groq or retained in Hindsight.

## Pre-Presentation Readiness Checklist
- [ ] Run `.\.venv\Scripts\python.exe demo_prep.py --reset-demo --all-scenarios` in `backend/`.
- [ ] Verify `backend/.env` and `frontend/.env` are populated (never commit or show `.env` on screen).
- [ ] Confirm `/api/health` returns `200 OK`.
- [ ] Confirm `CELERY_TASK_ALWAYS_EAGER=1` in local dev if Redis is not running, or start Redis + Celery worker.
