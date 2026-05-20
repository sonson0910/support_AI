# 🦊 GoClaw Pre-sales Solutions Architect Agent

> An Agentic AI system that automates SMB client discovery, education, solution blueprinting, and CRM handoff — built on the GoClaw multi-agent framework.

---

## 🏗️ Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    SMB Client (Web Chat)                     │
└────────────────────────────┬────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────┐
│              GoClaw Gateway (Golang Backend)                 │
│  ┌───────────────────────────────────────────────────────┐  │
│  │  8-Stage Pipeline:                                    │  │
│  │  context → history → prompt → think → act →           │  │
│  │  observe → memory → summarize                         │  │
│  └───────────────────────────────────────────────────────┘  │
│                                                             │
│  ┌────────────┐  ┌────────────┐  ┌────────────────────┐   │
│  │ Working    │  │ Episodic   │  │ Semantic           │   │
│  │ Memory     │  │ Memory     │  │ Memory (KG)        │   │
│  └────────────┘  └────────────┘  └────────────────────┘   │
│                                                             │
│  ┌────────────┐  ┌────────────┐                            │
│  │ Knowledge  │  │ SKILL.md   │                            │
│  │ Vault      │  │ (Agent     │                            │
│  │            │  │  Behavior) │                            │
│  └────────────┘  └────────────┘                            │
└────────────────────────────┬────────────────────────────────┘
                             │ MCP Protocol
                             ▼
┌─────────────────────────────────────────────────────────────┐
│              MCP CRM Server (Python)                         │
│  Tools: create_qualified_lead, get_lead, list_leads         │
│  ⚠️  HITL Approval Required for write actions               │
└─────────────────────────────────────────────────────────────┘
```

---

## 📁 Project Structure

```
go-claw-presales/
├── config.json                          # GoClaw gateway configuration
├── docker-compose.yml                   # Full deployment stack
├── prepare-env.sh                       # Environment setup script
├── init-db.sql                          # PostgreSQL schema + seed data
├── Dockerfile.go-claw                   # GoClaw gateway container
├── Dockerfile.mcp-crm                   # MCP CRM server container
├── go.mod                               # Go module definition
├── mcp_crm_server.py                    # MCP CRM server (Python)
├── skills/
│   └── presales_architect/
│       └── SKILL.md                     # Agent behavior & workflow
├── vault/
│   └── documents/                       # Knowledge vault files
├── logs/                                # Application logs
└── README.md                            # This file
```

---

## 🚀 Quick Start

### Prerequisites

- Docker & Docker Compose
- Anthropic API Key (Claude)
- OpenAI API Key (embeddings + fallback)

### Step 1: Setup Environment

```bash
# Make setup script executable
chmod +x prepare-env.sh

# Run setup
./prepare-env.sh

# Edit .env with your API keys
nano .env
```

### Step 2: Start the System

```bash
docker compose up -d
```

### Step 3: Verify

```bash
# Check all services are running
docker compose ps

# View gateway logs
docker compose logs -f go-claw

# View MCP CRM logs
docker compose logs -f mcp-crm-server
```

### Step 4: Test MCP CRM Server

```bash
# HTTP transport mode (separate terminal)
python mcp_crm_server.py --http

# Test with curl
curl http://localhost:8100/health
```

---

## 🔧 Configuration

### Environment Variables (`.env`)


| Variable            | Description                   | Default                        |
| ------------------- | ----------------------------- | ------------------------------ |
| `DB_PASSWORD`       | PostgreSQL password           | `go_claw_secret_2024`          |
| `ANTHROPIC_API_KEY` | Anthropic API key for Claude  | Required                       |
| `OPENAI_API_KEY`    | OpenAI API key for embeddings | Required                       |
| `CRM_API_KEY`       | Mock CRM API key              | `mock_crm_key_12345`           |
| `CRM_BASE_URL`      | Mock CRM base URL             | `https://mock-crm.example.com` |


### Key Configuration Points (`config.json`)

- **LLM Provider:** Anthropic Claude with OpenAI GPT-4o fallback
- **Database:** PostgreSQL 16 + pgvector (hybrid BM25 + semantic search)
- **Pipeline:** 8-stage (context → history → prompt → think → act → observe → memory → summarize)
- **Memory:** 3-tier (Working, Episodic, Semantic with Knowledge Graph)
- **MCP:** CRM server with HITL approval gates
- **Security:** RBAC, prompt injection defense, boundary markers

---

## 🤖 Agent Workflow

### Phase 1: Discovery

The agent asks targeted questions about:

- Current software stack (ERP/CRM/POS)
- Manual processes causing friction
- Team size and structure
- Budget range and decision timeline

### Phase 2: Educate & Pitch

The agent:

- Searches Knowledge Vault for relevant case studies
- Maps results to client's specific pain points
- Explains Agentic AI and MCP value proposition
- Presents ROI projections (30-50% range)

### Phase 3: Solution Blueprint

The agent generates a tailored 10-week implementation roadmap:

- **Phase 1 (Wk 1-3):** Foundation & Integration
- **Phase 2 (Wk 4-6):** Agent Development
- **Phase 3 (Wk 7-10):** Deployment & Optimization

### Phase 4: Handoff

The agent:

- Compiles discovery summary
- Calls `crm-server.create_qualified_lead` via MCP
- **Requires HITL approval** (5-minute timeout)
- Closes conversation gracefully

---

## 🔒 Security Features

### RBAC


| Role     | Permissions                                 |
| -------- | ------------------------------------------- |
| `admin`  | Full access                                 |
| `agent`  | Read, write memory, search vault, use tools |
| `client` | Read, chat only                             |


### HITL Gates

- All CRM write actions require human approval
- 5-minute timeout → auto-deny
- Full audit trail in `agent_evaluations` table

### Prompt Injection Defense

- Pattern-based detection
- Max input length enforcement
- Boundary markers for user input isolation

---

## 📊 MCP CRM Server Tools

### `create_qualified_lead`

Creates a new qualified lead with full discovery context.

**Required parameters:**

- `company_name` — Company name
- `pain_points` — Array of pain points
- `proposed_solution` — Solution summary

**Optional parameters:**

- `contact_name`, `contact_email`, `current_erp`, `industry`, `team_size`, `budget_range`, `timeline`, `discovery_summary`, `interest_level`

### `get_lead`

Retrieve a lead by ID.

### `list_leads`

List recent leads (default: 10, configurable limit).

---

## 🧪 Testing

### Test MCP Server Independently

```bash
# Start in HTTP mode
python mcp_crm_server.py --http

# In another terminal, test with MCP client
python -c "
import httpx
# Test health
r = httpx.get('http://localhost:8100/health')
print(r.text)
"
```

### Test GoClaw Gateway

```bash
# Health check
curl http://localhost:8080/health

# Admin panel
curl http://localhost:9090/admin/status
```

### Test Full Flow

1. Start all services: `docker compose up -d`
2. Send a test chat message to the gateway
3. Agent will run through Discovery → Educate → Blueprint → Handoff
4. Check CRM logs: `docker compose logs mcp-crm-server`
5. View created leads: `cat logs/leads.jsonl`

---

## 📈 Monitoring & Observability

- **Gateway Metrics:** `http://localhost:9100/metrics` (Prometheus format)
- **Tracing:** OTLP endpoint at `http://localhost:4317`
- **Admin Panel:** `http://localhost:9090`
- **Leads Log:** `logs/leads.jsonl` (JSONL format)
- **Agent Evaluations:** `agent_evaluations` table in PostgreSQL

---

## 🛑 Stopping the System

```bash
# Graceful shutdown
docker compose down

# Full cleanup (including volumes!)
docker compose down -v
```

---

## 📝 Notes

- The MCP CRM server stores leads in `logs/leads.jsonl` for persistence
- Seed data includes 4 case studies and 5 knowledge graph entities
- The GoClaw gateway binary is a stub — replace with actual GoClaw implementation
- All API keys should be rotated in production
- HITL approval in production should integrate with your team's notification system

---

*Built with 🦊 by the GoClaw AI Agency Team*