# IncidentMind AI – Hackathon Submission Content Kit

## 1. The Story & Learning Curve Demo Angle

Instead of walking through features one by one, frame the live demo around **one persona (an on-call SRE at 2:14 AM)** and **one clear learning curve**:

1. **Interaction 1 (Cold Start — Generic)**:
   - Open `DEMO_INCIDENT_1`: `payment-service` in `staging` throwing `sqlalchemy.exc.TimeoutError: QueuePool limit of size 15 overflow 5 reached`.
   - With no prior verified memory, the Investigation Agent gives a broad, generic hypothesis list (check DB CPU, check network, check pool config).
2. **Human Verification & Hindsight Retention**:
   - The on-call SRE resolves it (`pool_size` exhaustion from unclosed sessions under retry bursts) and marks it **Engineer Verified**.
   - Only this verified resolution is retained in the organization's isolated Hindsight Cloud bank.
3. **Interaction 5+ / 20+ (Memory-Powered — Personalized)**:
   - Run `scripts/seed_demo.py` (or stage `DEMO_INCIDENT_2`) and open **Why Memory Matters** (`/why-memory`) and **Memory Intelligence** (`/memory-intelligence`).
   - When the next `payment-service` retry-storm incident hits, `MemoryAgent` immediately recalls the verified precedent, `InvestigationAgent` ranks the exact root cause higher with `supporting_historical_evidence`, and **AI Accuracy (With Memory)** visibly climbs on the learning curve.

---

## 2. How Hindsight Memory Is Used in IncidentMind AI

- **Organization-Isolated Memory Banks**: Every organization has its own `hindsight_bank_id` (`app/services/hindsight_service.py`), blocking cross-organization memory leakage.
- **Semantic Recall & Explainable Ranking**: `MemoryAgent` queries Hindsight Cloud (`recall_similar_incidents`) using sanitized incident symptoms and error signatures, then `enrich_memory_explainability` scores similarity reasons, differences from the current incident, and `resolution_relevance`.
- **Verified-Only Retention**: `VerificationAgent` enforces `human_verification_required: true` and `auto_verified: false`. Only resolutions explicitly verified by an engineer (`engineer_verified: true`) are retained (`retain_verified_resolution`)—never unverified AI hypotheses, raw error logs, or secrets (`app/utils/sanitizer.py`).
- **Measurable Learning Curve**: `analytics_service.py` and `WhyMemoryMattersPage` compare AI hypothesis accuracy with memory vs. without memory across resolved incidents.

---

## 3. Ready-to-Publish Technical Article (Case Study)

**Title**: *Why Most AI Incident Responders Repeat the Same Mistakes — And How Verified-Only Memory Fixes It*

At 2:14 AM, your checkout API starts returning 500s. Logs show `QueuePool limit of size 15 overflow 5 reached`. The worst part? Your team solved this exact failure three months ago—but the fix is buried in an old Slack thread.

When we built **IncidentMind AI**, we realized stateless LLM wrappers have two fatal flaws in production SRE workflows:
1. **They have amnesia** — every outage starts from zero.
2. **They are unsafe if left unchecked** — hallucinated fixes or auto-executed commands can turn a minor degradation into a full outage.

### Our Architecture: 5 Agents + Verified-Only Hindsight Memory + Human Governance
IncidentMind AI coordinates five specialized agents via `OrchestratorAgent` (Flask + Celery + Redis):
- **Triage Agent** classifies severity, category, and service impact.
- **Memory Agent** queries an organization-isolated **Hindsight Cloud** bank for past incidents.
- **Investigation Agent** uses **Groq** (`openai/gpt-oss-120b` with `openai/gpt-oss-20b` fallback) with bounded context to compare current telemetry against recalled history and rank root-cause hypotheses with `evidence_against` and `confidence_reasoning`.
- **Remediation Agent** proposes P1/P2 steps—every action marked `requires_approval: true`.
- **Verification Agent** enforces `auto_verified: false` until a human engineer submits and verifies the actual resolution.

### The Golden Rule: Never Retain Unverified AI Guesses
If an AI hallucinates a fix and stores it back into memory, future investigations get worse. In IncidentMind AI, **only engineer-verified resolutions** are retained in Hindsight Cloud, with secrets redacted before leaving the server.

Over 5, 10, and 20+ incidents, the platform builds a verified institutional memory—turning 2 AM guesswork into fast, evidence-backed incident response where humans stay in full control.

---

## 4. Ready-to-Post Social Media Update (LinkedIn / X)

> **LinkedIn Post Draft:**
> Every SRE knows the pain of solving the *exact same* 2 AM production outage twice because the last fix was buried in a chat thread.
>
> That's why we built **IncidentMind AI** — a human-in-the-loop, multi-agent SRE platform powered by **Groq** and **Hindsight Cloud**.
>
> Instead of a stateless chatbot, IncidentMind AI runs a 5-agent pipeline (Triage → Memory → Investigation → Remediation → Verification) with two strict rules:
> 1. **Verified-Only Memory**: Only engineer-verified resolutions are retained in Hindsight Cloud—never unverified AI guesses or raw secrets.
> 2. **Human Governance**: AI never auto-executes production changes (`requires_approval: true`) and never auto-verifies fixes (`auto_verified: false`).
>
> Watching the agent evolve from generic first-run hypotheses to stack-specific, evidence-backed root-cause analysis as Hindsight memory grows has been the highlight of this build.
>
> #AIOps #SRE #IncidentManagement #Hindsight #Groq #MultiAgentAI #Hackathon

---

## 5. Submission Checklist
- [ ] **GitHub Repository**: Clean, documented code (`docs/` + `README.md`), no `.env` or secrets committed.
- [ ] **Demo Video**: Record the 5-minute walkthrough from `docs/HACKATHON_DEMO_SCRIPT.md` highlighting Interaction 1 vs. Memory-Assisted Investigation + Approval Center.
- [ ] **Live Project Demo**: Run `demo_prep.py --reset-demo --all-scenarios` before presenting.
- [ ] **Content Deliverables**: Publish the Article, Social Media post, and Demo Video per the official Content Guide.
