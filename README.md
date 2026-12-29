# StratoCore.ai

StratoCore.ai is an AI-assisted maintenance workspace for aerospace manufacturing robots. It brings together equipment manuals, maintenance records, and live sensor readings so technicians can investigate anomalies, ask questions about a machine, and generate a PDF report when needed.

**The ML app used by the MCP server is live on Google Cloud Run in `asia-south1`.** [StratoCore ML service](https://stratocore-ml-service-404891787655.asia-south1.run.app/docs)

## What you can do

- **Investigate a machine in chat.** Ask about a robot by ID, review source material and workflow steps, and return to saved conversations.
- **Compare documentation with current readings.** The backend combines retrieved document chunks, Neo4j relationships, and live sensor data when the workflow calls for them.
- **Generate a maintenance report.** When the workflow offers a report, approve it in chat to receive a downloadable PDF. The backend requests a prediction for the selected machine on both the report and insights paths.
- **Add maintenance material.** Upload PDFs for document retrieval or structured CSVs for Neo4j ingestion. The PDF pipeline uses PyMuPDF and PaddleOCR and breaks documents into searchable chunks.
- **Use voice and review activity.** The app provides Google Cloud Speech-to-Text transcription, Edge TTS playback, alert assignment, feedback, and application and token-usage analytics.
- **Sign in to a workspace.** The backend issues JWTs and supports password and face-based login. The frontend protects workspace, dashboard, analytics, settings, and profile routes.

## Demo equipment

| ID | Robot |
| --- | --- |
| `R101` | Wing Positioning & Fixturing |
| `R102` | Friction Stir Welding |
| `R103` | Automated Riveting |
| `R104` | Paint & Protective Coating |
| `R105` | Vision Inspection |

## Architecture

| Component | Role |
| --- | --- |
| [Angular frontend](Frontend/) | Chat workspace, source previews, report approval, sensor dashboard, analytics, and account screens. |
| [FastAPI backend](Backend/main.py) | HTTP API for authentication, sessions, chat, uploads, audio, alerts, and usage. Starts MCP tool discovery during application startup. |
| [LangGraph workflow](Backend/Graph/builder.py) | Applies input guardrails, extracts entities, and routes requests to document retrieval, graph retrieval, or tools. Reranks evidence using Jina and can rewrite a query before generating an answer. |
| [Models and retrieval](Backend/Services/llm.py) | Configures Gemini and embeddings through Vertex AI, Chroma for document search and semantic caching, Neo4j for graph retrieval, and PaddleOCR for document processing. |
| [Local persistence](Backend/Database/db.py) | SQLite stores users, conversation history, and token usage. LangGraph uses an in-memory checkpointer for active workflow state, including pending report approvals. A backend restart clears those checkpoints. |

## LangGraph workflow

[The graph definition](Backend/Graph/builder.py) wires together [the workflow nodes](Backend/Graph/graph_nodes.py). FastAPI uses the chat session ID as the graph thread ID so a follow-up request can resume a pending step.

```mermaid
flowchart TD
    Start["Chat request"] --> Input["Local guardrails: profanity, toxicity, and PII masking"]
    Input -->|Blocked| Reject["Return rejection"]
    Input -->|Allowed| Cache{"Similar greeting in Chroma cache?"}
    Cache -->|Hit| Greeting["Return cached greeting"]
    Cache -->|Miss| Policy{"Model policy and intent check"}
    Policy -->|Violation or out of scope| Reject
    Policy -->|Greeting| Store["Cache and return greeting"]
    Policy -->|In domain or conversation memory| Entity["Extract machine ID using chat context"]
    Entity -->|Direct response or clarification| Reply["Return response"]
    Entity -->|Sensor tool call emitted| FanOut["Start parallel retrieval"]
    FanOut --> Vector["Chroma: retrieve manual segments"]
    FanOut --> Graph["Neo4j: look up failure history"]
    FanOut --> Sensor["Cloud Run: GET /live-sensors/{m_id}"]
    Vector --> Rank["Rerank manual segments with Jina"]
    Graph --> Rank
    Sensor --> Rank
    Rank --> Evidence{"Weak manual evidence on first pass?"}
    Evidence -->|Yes| Rewrite["Rewrite query and retry vector retrieval once"]
    Rewrite --> Vector
    Evidence -->|No| Approval["Pause for report approval"]
    Approval -->|Resume with user choice| Predict["Cloud Run: POST /predict/{machine_id}"]
    Predict --> Generate["Generate report text or chat insights"]
    Generate --> Output{"Output guardrails"}
    Output -->|Blocked| Fallback["Return fallback message"]
    Output -->|Allowed and masked| Result["Return chat response or downloadable PDF"]
```

1. **Validate and route.** The guardrail node checks the message and can end the workflow with a rejection, a scope reminder, or a greeting. In-domain and conversation-memory requests proceed to entity extraction.
2. **Identify the machine.** The entity extraction node uses the conversation to find the machine ID. It can respond directly or ask for clarification. When it emits a sensor tool call, LangGraph starts three branches in parallel.
3. **Gather evidence.** Runs three retrieval branches in parallel for the target machine: live sensor readings fetched via MCP from Cloud Run (GET /live-sensors/{m_id}), machine-filtered manual segments from Chroma, and root-cause failure chain lookups from Neo4j via kgraph (graph_rag_retrieval).
4. **Rerank and retry retrieval.** Jina reranks the manual segments. If no segment scores at least `0.1` on the first pass, the graph rewrites the query and retries vector retrieval once. The generation step receives the selected document text, available graph evidence, and sensor data.
5. **Pause for report approval.** The final node calls LangGraph's `interrupt()` to ask whether to generate a report. The frontend sends the choice to the same chat endpoint, and FastAPI resumes the graph with `Command(resume=...)`. After either choice, the node requests a Cloud Run anomaly prediction and generates a response. Approval selects the report prompt and enables PDF generation. Declining selects the shorter insights prompt.
6. **Validate and return.** The final node checks and masks the generated response before returning it. The chat API also carries source references and workflow events for the frontend.

## Guardrail system

[The guardrail service](Backend/Services/guardrail.py) provides local text checks and masking. The graph adds a model-based policy check on cache misses.

| Stage | Checks and behavior |
| --- | --- |
| Input validation | `better-profanity` blocks messages it flags. Detoxify blocks messages with a toxicity score of `0.7` or higher. |
| PII masking | Presidio detects entities such as names, emails, and phone numbers and replaces them with placeholders. Regular expressions also mask matching identifiers, IP addresses, and token patterns. |
| Model-based review | On a cache miss, the policy model receives the masked latest message alongside conversation history. It checks for prompt injection, jailbreak attempts, and out-of-scope requests, then classifies allowed requests as greetings, in-domain questions, or conversation-memory requests. |
| Document and answer checks | Vector ingestion masks document chunks before indexing. Final generation masks retrieved text strings before sending them to the model. The generated answer passes through the profanity and toxicity checks and PII masking before the user receives it. |

The current masking boundaries matter when handling sensitive data. The graph retains the original message for downstream nodes, and structured sensor data is passed through as received. The local cache also uses the original greeting text as its search and storage input.

## Semantic caching

[The greeting cache](Backend/Semantic_Caching/caching.py) uses Vertex AI `text-embedding-004` embeddings and the Chroma `semantic_cache` collection. When the backend runs from `Backend/`, it persists to `Backend/Semantic_Caching/chroma_cache/`. The document knowledge base uses a different Chroma collection.

1. After local input validation, the guardrail node looks up the five nearest cached queries.
2. It deletes expired entries encountered during the lookup. The time to live is **30 minutes** from creation.
3. It reuses the first unexpired result whose Chroma distance score is **`0.2` or lower**. A hit returns the stored greeting before the model-based policy and intent step, so differently worded greetings can share a response.
4. On a miss, the workflow calls the policy model. It only writes a cache entry when the model classifies the request as a greeting. Maintenance answers, live sensor readings, and reports are generated through the regular workflow.

## MCP and the Cloud Run ML app

The [MCP client](Backend/Tools/mcp_client.py) launches the [FastMCP server](Backend/Mcp_Server/mcp_server.py) as a local Python subprocess and communicates with it over standard input and output (`stdio`). The server exposes `get_sensor_data(m_id)`, which sends an HTTPS request to the live ML app and returns the sensor response to the backend.

| Caller | Cloud Run endpoint | Purpose |
| --- | --- | --- |
| MCP tool `get_sensor_data(m_id)` | `GET /live-sensors/{m_id}` | Read current sensor data for a machine. |
| [LangGraph final generation node](Backend/Graph/graph_nodes.py) | `POST /predict/{machine_id}` | Request the machine prediction used in reports and chat insights. |

For example, the following PowerShell command checks the same endpoint that the MCP tool uses for `R101`.

```powershell
Invoke-RestMethod 'https://stratocore-ml-service-404891787655.asia-south1.run.app/live-sensors/R101'
```

The Angular dashboard separately calls `http://127.0.0.1:5000/current-sensors` and `http://127.0.0.1:5000/simulate-sensor`. Those dashboard controls require a service at that address. The chat sensor tool uses the Cloud Run URL shown above.

## Run locally on Windows

### Prerequisites

- Python 3.12 and PowerShell.
- Node.js 24 and npm for the Angular frontend.
- A Google Cloud project with credentials for Vertex AI and Cloud Speech-to-Text, an accessible Neo4j database, and a Jina reranker API key.
- Network access to Cloud Run and the configured model services. The first backend start can also download local model assets.

### 1. Configure and start the backend

From the repository root, create a Python environment and copy the sample configuration if you do not already have a local `Backend/.env`.

```powershell
Set-Location Backend
py -3.12 -m venv .venv
. .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Fill in [`Backend/.env.example`](Backend/.env.example)'s settings in your local `Backend/.env`.

| Variables | What to supply |
| --- | --- |
| `JWT_SECRET_KEY` | A strong secret used for token signing. |
| `JWT_ALGORITHM`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | The template defaults are `HS256` and `60` minutes. |
| `GCP_PROJECT_ID`, `GCP_LOCATION` | The Google Cloud project and Vertex AI location for the configured models. |
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to an authorized Google credential file if you use file-based credentials. |
| `neo4j_url`, `neo4j_username`, `neo4j_password`, `neo4j_db_name` | Connection settings for the Neo4j graph. The lowercase environment variable names match the code. |
| `JINA_RERANKER_API_KEY` | API key used to rerank retrieved evidence. |

Keep secrets and credential files out of version control. Start FastAPI from `Backend/` so its relative SQLite and Chroma paths resolve correctly. The active environment also puts the Python executable used by the MCP subprocess on your path.

```powershell
New-Item -ItemType Directory -Force -Path Audio, Reports | Out-Null
python -m uvicorn main:app --reload --host localhost --port 8000
```

Open [FastAPI Swagger UI](http://localhost:8000/docs) or check [the health endpoint](http://localhost:8000/health). Read the backend startup log for MCP discovery and model initialization messages.

### 2. Start the frontend

In a second PowerShell terminal, run the following from the repository root.

```powershell
Set-Location Frontend
npm ci
npm start
```

Open [StratoCore.ai](http://localhost:4200), register or sign in, and start a chat. The frontend expects the API at `http://localhost:8000`, and the backend allows the local Angular origin `http://localhost:4200`.

### 3. Try an investigation

1. Open **Chat** and ask, “What are the current sensor readings for R103?”
2. Ask, “What should I check if R103’s pneumatic pressure drops?” Review the sources returned with the response.
3. Approve report generation if the chat offers it. Open or download the resulting PDF from the conversation.
4. If the knowledge base needs data, upload a sample PDF from [Rag_Documents](Backend/Rag/Rag_Documents/) or a supported graph CSV from [Graph_needs_ingestion](Backend/Rag/Graph_needs_ingestion/).

## API reference

The complete request and response schemas are available in [Swagger UI](http://localhost:8000/docs). Use the JWT returned by sign-in as a bearer token for protected endpoints.

| Method and path | Purpose |
| --- | --- |
| `POST /auth/register`, `POST /auth/login`, `POST /auth/face-login`, `GET /auth/me` | Create an account, sign in, or retrieve the signed-in user. |
| `GET /new-session`, `GET /loadsessions`, `GET /session/{session_id}`, `DELETE /deletesession/{session_id}` | Create, list, open, or delete chat sessions. |
| `POST /chat/{session_id}` | Send a message or resume after a report approval prompt. |
| `POST /upload-document`, `POST /transcribe` | Upload PDF or CSV material, or transcribe recorded audio. |
| `GET /fetch-alerts`, `POST /assign-alert/{machine_id}` | Retrieve and assign machine alerts. |
| `POST /feedback`, `GET /dashboard`, `GET /token-usage`, `GET /health` | Submit feedback and retrieve analytics, usage, or health information. |

## Repository layout

| Path | Contents |
| --- | --- |
| [Backend/Auth](Backend/Auth/) | Account routes, JWT dependencies, and face validation and matching. |
| [Backend/Graph](Backend/Graph/) | LangGraph state, routing, retrieval, and tool execution. |
| [Backend/Rag](Backend/Rag/) | Ingestion code, sample documents, graph datasets, and evaluation scripts. |
| [Backend/Mcp_Server](Backend/Mcp_Server/) and [Backend/Tools](Backend/Tools/) | FastMCP tool implementation and backend client. |
| [Backend/Services](Backend/Services/) | Model setup, guardrails, audio, retries, and reporting. |
| [Backend/Semantic_Caching](Backend/Semantic_Caching/) | Chroma-backed semantic cache. |
| [Frontend/src/app](Frontend/src/app/) | Angular routes, components, services, and API models. |

Run `npm run build` or `npm test` from `Frontend/` to build or test the Angular app.

