# IncidentMind AI – Synthetic Demo Scenarios

All scenarios below are defined in `backend/demo_prep.py` using the `[SYNTHETIC DEMO]` prefix so they can be safely staged and reset without touching real user data.

## Scenario 1: Database Performance Degradation (`DEMO_INCIDENT_1` & `DEMO_INCIDENT_2`)
- **Service**: `payment-service` (`staging`, `high`, `database`)
- **Symptoms**: PostgreSQL `QueuePool limit of size 15 overflow 5 reached`, API latency > 30s, HTTP 500s.
- **Demo Focus**: Run `DEMO_INCIDENT_1`, submit and verify a resolution, retain it in Hindsight Cloud, then run `DEMO_INCIDENT_2` to demonstrate verified historical memory recall.

## Scenario 2: Network Failure (`DEMO_INCIDENT_NETWORK`)
- **Service**: `checkout-api` (`staging`, `high`, `network`)
- **Symptoms**: `502 Bad Gateway`, `upstream timed out (110: Connection timed out)` calling `payment-gateway:443`, p99 latency spike to 10.4s.
- **Demo Focus**: Show `TriageAgent` availability-impact detection, `InvestigationAgent` hypothesis ranking, and `RemediationAgent` safe P1 read-only validation steps.

## Scenario 3: API Availability Failure (`DEMO_INCIDENT_API`)
- **Service**: `auth-gateway` (`staging`, `critical`, `api`)
- **Symptoms**: `HTTP 503 Service Unavailable` on 38% of token refresh requests; circuit breaker `OPEN` on `token-verifier`.
- **Demo Focus**: Show critical-severity triage, `Approval Center` review workflow, incident assignment, and audit trail logging.

## Staging Command
```powershell
cd backend
.\.venv\Scripts\python.exe demo_prep.py --reset-demo --all-scenarios
```
