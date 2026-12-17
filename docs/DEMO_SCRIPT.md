# IncidentMind AI — 3-Minute Live Demo Script

**Persona:** On-call SRE at 2:00 a.m.
**Workflow:** Single focused incident-investigation loop showing **Memory OFF vs Memory ON**, **Proactive Pattern Recognition**, **Verified-Only Learning**, and the **Learning Curve**.

---

## Pre-Demo Check (30 seconds before going on stage)
1. Ensure Flask backend (`http://127.0.0.1:5000`) and Vite frontend (`http://127.0.0.1:5173`) are running and signed in via Supabase Auth.
2. Confirm 25 historical incidents are seeded (`backend\.venv\Scripts\python.exe scripts\seed_demo.py` or click **Run demo scenario** once backstage).

---

## 0:00 – 0:30 | Hook: "It's 2:00 a.m. and Checkout Is Failing"
- **Where:** Landing page (`/` — **AI Agents Catalog**)
- **Talking point:**
  > *"It's 2:00 a.m. PagerDuty wakes you up—checkout is throwing 500s. Most AI assistants treat every outage like day zero, guessing from raw logs without remembering that the exact same failure happened two weeks ago."*
- **Click:** Click the green **`Run demo scenario`** button on the landing hero.
- **What judges see:** The backend stages a live critical `checkout-api` outage (`[LIVE DEMO] Checkout API PostgreSQL QueuePool exhaustion during 2am flash sale`) and opens it directly in the **Incident Response Agent** (`/agent`).

---

## 0:30 – 1:10 | Proactive Memory: Before You Even Click Investigate
- **Where:** **Incident Response Agent** (`/agent?incidentId=...`)
- **Talking point:**
  > *"Before we even spend an LLM token, IncidentMind AI detects that this alert matches past engineer-verified resolutions."*
- **Point out on screen:**
  - The amber **`Recurring pattern detected`** advisory banner (`Matched 4 past verified resolutions`), clickable historical incident IDs (`INC-xxxx`), and the verified fix that worked previously (`Wrapped order retry DB calls in explicit context-managed sessions`).
  - Point out the safety badge: **`Advisory only · Engineer confirmation required`**—it never auto-executes production commands.

---

## 1:10 – 2:05 | Money Shot: Memory OFF vs. Memory ON Side-by-Side (`Compare`)
- **Click:** Click the **`Compare`** button next to the **`Memory: ON / OFF`** toggle.
- **Talking point while running (takes a few seconds):**
  > *"Let's prove how Hindsight memory changes the agent's reasoning. Compare runs the exact same incident twice: first completely stateless with Memory OFF, then with Hindsight Cloud recall turned ON."*
- **Walk through the Side-by-Side Comparison view:**
  1. Point to **"What Changed Because of Memory"**: confidence shift, memories recalled (`INC-xxxx`), hypothesis shift, and tailored remediation.
  2. Left column (**Memory: OFF**): Generic database troubleshooting hypotheses without institutional context.
  3. Right column (**Memory: ON**): Higher confidence, explicit historical citations, **`Influenced this analysis`** badge, why each memory matched, and the exact confirmed root cause + verified fix from prior outages.

---

## 2:05 – 2:35 | Verified-Only Retention & Feedback Loop
- **Click:** Click **`Confirm Resolution`**.
- **Fill quickly:**
  - Confirmed Root Cause & Fix Applied (e.g., *"Closed leaked checkout retry SQLAlchemy session via context manager"*).
  - Highlight the accuracy feedback control: **`Was the AI's top hypothesis accurate? -> Yes — Accurate`**.
- **Click:** **`Confirm Resolution`**.
- **Talking point:**
  > *"Notice our verified-only memory policy: raw logs, secrets, and unverified AI guesses are never stored in Hindsight. Only this engineer-confirmed fix is persisted in SQL and retained in Hindsight Cloud—with positive feedback boosting its ranking next time."*

---

## 2:35 – 3:00 | Learning Curve & Chronological Replay
- **Click:** Sidebar → **`Analytics`** (`/analytics`), scroll to **Learning Curve** and click **`Replay demo`**.
- **Talking point:**
  > *"Every confirmed outage makes the agent measurably smarter. Here in the Learning Curve—computed strictly from real database records—you can step through Incident #1 (cold start, no prior memory), Incident #2 (first recalled fix cuts investigation time), and Incident #3 (recurring root-cause pattern recognized)."*
- **Close:**
  > *"With Hindsight Cloud memory, IncidentMind AI remembers why production broke, proves how memory improved the diagnosis, and keeps humans safely in control."*
