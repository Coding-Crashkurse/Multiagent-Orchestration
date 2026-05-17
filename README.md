# Multi-Agent Vacation Booking System

## What this project is about

This is a multi-agent system for booking vacations. A central orchestrator
(built with LangGraph) receives a customer request, decides via an LLM — based
on the published Agent Cards of the sub-agents — which specialized booking
agents to call and in which order, then delegates over the **A2A protocol** to
dedicated agents for flights, hotels and rental cars. Each sub-agent uses
LangChain/LangGraph with FastMCP tools backed by an in-memory database. The
orchestrator aggregates all results. A dedicated **Invoice Agent** generates
the combined PDF invoice and sends it back — but only after the user
**explicitly confirms a binding booking** ("Ich buche das hiermit
verbindlich"); intent recognition gates this. A FastAPI web UI provides a
simple chat frontend.

The chat is **stateful via metadata**: the frontend keeps the conversation
and passes it on every request in the A2A metadata key `historie`. The
orchestrator uses it for routing follow-ups ("und ein Hotel dazu") and
forwards it unchanged to the sub-agents. If the key is absent, there is no
history (stateless, backward compatible). The orchestrator itself holds **no
domain knowledge** — it is a pure router/aggregator; availability knowledge
lives only in the sub-agents.

Non-travel questions (e.g. "What is the capital of France?") are politely
rejected. Prices are in EUR, all agent answers are in German.

### Architecture

```
Browser ──> client.py (FastAPI :8000)   [hält Chat-Verlauf]
                 │  A2A (+ metadata.historie)
                 ▼
        server1.py  Orchestrator (LangGraph :9001)
            │ A2A         │ A2A          │ A2A            │ A2A (bei Bestätigung)
            ▼             ▼              ▼                ▼
   server2.py :9002  server3.py :9003  server4.py :9004  server5.py :9005
     Flight agent      Hotel agent       Car-rental agent  Invoice agent
        │ MCP tools       │ MCP tools       │ MCP tools       │ reportlab -> PDF
   mcp_flight.py     mcp_hotel.py      mcp_car.py
   (in-memory DB)    (in-memory DB)    (in-memory DB)
```

Agent discovery: every agent publishes an Agent Card at
`/.well-known/agent-card.json`.

| Service | Port |
|---|---|
| Client web UI | 8000 |
| Orchestrator | 9001 |
| Flight agent | 9002 |
| Hotel agent | 9003 |
| Car-rental agent | 9004 |
| Invoice agent | 9005 |

## How to run it

### 1. Prerequisites

- Python 3.13 and [`uv`](https://docs.astral.sh/uv/) installed.

### 2. Install dependencies

```bash
uv sync
```

### 3. Configure the API key

Create a `.env` file in the project root:

```env
OPENAI_API_KEY=sk-...
```

### 4. Start all services

The start scripts are **non-blocking**: they launch all 5 services in the
background (logs in `./logs/`) and return control to your terminal
immediately.

**Windows (PowerShell):**

```powershell
./start.ps1            # start all 5 services (background, terminal stays free)
./start.ps1 -Status    # show which services are up
./start.ps1 -Stop      # stop all services
./start.ps1 -Windows   # optional: start in visible windows (live logs)
```

**Linux / macOS / Git-Bash:**

```bash
./start.sh             # start all 5 services (background, terminal stays free)
./start.sh status      # show which services are up
./start.sh stop        # stop all services
```

**Manual start (6 separate terminals, order matters: 2-5 first, then 1, then client):**

```bash
uv run python server2.py   # Flight agent      :9002
uv run python server3.py   # Hotel agent       :9003
uv run python server4.py   # Car-rental agent  :9004
uv run python server5.py   # Invoice agent     :9005
uv run python server1.py   # Orchestrator      :9001
uv run python client.py    # Web UI            :8000
```

### 5. Open the web UI

```
http://localhost:8000
```

### Optional: run an MCP tool server standalone (stdio)

```bash
uv run python mcp_flight.py
uv run python mcp_hotel.py
uv run python mcp_car.py
```

### Example requests

- "Buche mir Flug, Hotel und Mietwagen nach Palma de Mallorca vom 15. bis
  22. August 2025 für Markus Müller, 2 Personen."
- "Ich brauche nur einen Flug von München nach Rom am 15. August 2025 für
  Anna Schmidt."
- "Was ist die Hauptstadt von Frankreich?"  (gets politely rejected)

> The dummy data is set in **August 2025** (outbound 15.08., return 22.08.;
> destinations: Mallorca, Rom, New York, Barcelona, Antalya). Return flights
> exist only from Mallorca and Rom.

## Useful commands

| Purpose | Command |
|---|---|
| Install / sync dependencies | `uv sync` |
| Start everything (Windows, non-blocking) | `./start.ps1` |
| Status (Windows) | `./start.ps1 -Status` |
| Stop everything (Windows) | `./start.ps1 -Stop` |
| Start everything (bash, non-blocking) | `./start.sh` |
| Status (bash) | `./start.sh status` |
| Stop everything (bash) | `./start.sh stop` |
| Run flight agent | `uv run python server2.py` |
| Run hotel agent | `uv run python server3.py` |
| Run car-rental agent | `uv run python server4.py` |
| Run invoice agent | `uv run python server5.py` |
| Run orchestrator | `uv run python server1.py` |
| Run web UI | `uv run python client.py` |
| Run an MCP server standalone | `uv run python mcp_flight.py` |
| Check a service is up | `curl http://localhost:9002/.well-known/agent-card.json` |
| Open the app | `http://localhost:8000` |

## Tech notes

- **`a2a-sdk` is pinned to `1.0.3` (the 1.x line).** This is the
  protobuf-based API: agent cards and messages are `a2a_pb2.*` protobuf
  messages, the ASGI app is assembled from `create_agent_card_routes` +
  `create_jsonrpc_routes` (no `A2AStarletteApplication`), agents enqueue a
  `Task` then drive it via `TaskUpdater`, and the client uses `ClientFactory`
  and iterates `StreamResponse` events.
- `agent_base.py` centralizes all A2A 1.x plumbing (proto card builder,
  Starlette app runner, `text_part`/`file_part`, metadata→dict, the
  `a2a_call` client helper, the shared sub-agent executor) so server1–5 and
  the client share one source of truth.
- MCP tools (`mcp_*.py`) are defined as `@mcp.tool()` **and** are directly
  importable — the sub-agents use them in-process as LangChain tools. Each
  `mcp_*.py` can additionally run standalone as a stdio MCP server.
- PDF invoices are written to `invoices/` and returned to the client as an
  A2A artifact: a protobuf `Part` with raw bytes
  (`Part(raw=…, filename=…, media_type="application/pdf")`).
