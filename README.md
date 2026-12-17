# 🚨 IncidentMind AI

### AI-Powered Incident Management & Autonomous Investigation Platform

**IncidentMind AI** is an intelligent incident management platform that uses multiple specialized AI agents and persistent memory to investigate incidents, identify root causes, recommend remediation, and verify resolutions.

Built for **Hack With Hyderabad 4.0**.

---
## 🖥️ Application Preview

![IncidentMind AI Dashboard](screenshots/homepage.png)
## 🎥 Project Demo

Watch IncidentMind AI in action:

[▶️ Watch the Demo Video](https://drive.google.com/file/d/1YHiQSCRG1_LjS8DQJIWyeVLNUAdQ3SB8/view?usp=drivesdk)

The demo covers:
- Incident creation and AI-powered triage.
- Five-agent orchestration.
- Historical memory retrieval.
- Human-approved remediation.
- Resolution verification.
- Monitoring and analytics.

## 🌟 Key Features

- **AI-Powered Triage:** Automatically analyzes and classifies incidents.
- **Five Specialized AI Agents:** Triage, Memory, Investigation, Remediation, and Verification.
- **Persistent AI Memory:** Uses Hindsight to recall verified historical incident knowledge.
- **Root Cause Investigation:** Analyzes incident context and historical patterns.
- **Human-Approved Remediation:** Requires human approval before remediation actions.
- **Resolution Verification:** Supports human verification of incident resolution.
- **Monitoring & Analytics:** Tracks incidents, trends, and agent activity.
- **Collaboration:** Supports assignments, comments, notifications, and audit trails.
- **Role-Based Access:** Admin, Engineer, and Viewer permissions.

## 🤖 AI Agent Architecture

| Agent | Responsibility |
|---|---|
| Triage Agent | Classifies and prioritizes incidents |
| Memory Agent | Retrieves relevant historical knowledge |
| Investigation Agent | Investigates root causes |
| Remediation Agent | Recommends corrective actions |
| Verification Agent | Checks proposed resolutions |

## 🏗️ Technology Stack

**Frontend**
- React
- TypeScript
- Vite

**Backend**
- Python
- Flask
- SQLAlchemy

**AI & Memory**
- Groq LLM
- Hindsight Cloud

**Database & Authentication**
- SQLite / PostgreSQL
- Supabase Authentication

**Background Processing**
- Celery
- Redis

## 📂 Project Structure

```text
IncidentMindAI/
├── backend/
│   ├── app/
│   │   ├── agents/
│   │   ├── models/
│   │   ├── routes/
│   │   ├── services/
│   │   ├── tasks/
│   │   └── utils/
│   ├── tests/
│   ├── run.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   └── api/
│   └── package.json
├── docs/
├── presentation/
├── render.yaml
└── README.md
```

## ⚙️ Run Locally

### 1. Clone the repository

```bash
git clone https://github.com/Gopi0311/IncidentMindAI.git
cd IncidentMindAI
```

### 2. Backend setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Configure the backend environment variables using `backend/.env.example` and `docs/ENVIRONMENT_VARIABLES.md`.

Start Flask:

```powershell
python run.py
```

Backend: `http://127.0.0.1:5000`

### 3. Frontend setup

Open another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Frontend: `http://localhost:5173`

Configure frontend environment variables using `frontend/.env.example`.

### 4. Background worker

For asynchronous processing, configure Redis and start the Celery worker:

```powershell
cd backend
.\.venv\Scripts\celery.exe -A celery_worker.celery_app worker --loglevel=info --pool=solo
```

Refer to the documentation for complete environment and service configuration.

## 🔐 Security & Governance

- Human approval for remediation.
- Verified-only incident memory retention.
- Role-based access control.
- Organization-level data isolation.
- Secret sanitization and protection.
- Audit trails for important activities.

## 📚 Documentation

Explore the [`docs/`](docs/) folder for:

- Architecture overview
- API documentation
- Agent architecture
- Deployment guide
- Security architecture
- Demo guide
- Hackathon presentation and Q&A

## 🎯 Project Goal

To make incident management smarter, faster, and more reliable through collaborative AI agents, contextual memory, explainable investigation, and human-controlled remediation.

## 👨‍💻 Built For

**Hack With Hyderabad 4.0**

GitHub Repository: https://github.com/Gopi0311/IncidentMindAI

---

*IncidentMind AI — Investigate smarter. Resolve faster. Remember everything.*