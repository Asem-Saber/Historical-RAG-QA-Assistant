# Quire

A multi-tenant document research platform. Upload PDFs, have them parsed and
indexed, then ask questions and get answers where every claim carries the page
it came from.

Documents are parsed by [docling](https://github.com/docling-project/docling)
into structured elements — text, tables, figures, formulas — chunked along
heading boundaries, embedded, and stored in Qdrant for hybrid dense/sparse
retrieval. Answers stream back over SSE with numbered citations that link to the
retrieved passages, figures included.

## Stack

| Piece | What it does |
| --- | --- |
| FastAPI | HTTP API, JWT auth, SSE streaming |
| Postgres | users, documents, chat sessions and messages |
| Qdrant | chunk vectors, dense + sparse |
| SeaweedFS | S3-compatible storage for uploads and extracted figures |
| Temporal | durable ingestion workflow with compensation |
| LiteLLM | one endpoint in front of the embedding and chat models |
| React + Vite | the reading room, served by nginx in production |

## Prerequisites

- Docker and Docker Compose
- [uv](https://docs.astral.sh/uv/) and Python 3.11+ — only to run the backend
  from source or to run the tests
- Node 22 — only to run the frontend from source

Copy the secrets into a `.env` beside `docker-compose.yml`:

```
POSTGRES_PASSWORD=
SEAWEEDFS_ACCESS_KEY=
SEAWEEDFS_SECRET_KEY=
OPENROUTER_API_KEY=
LITELLM_MASTER_KEY=
BASE_URL=http://localhost:4000/v1
JWT_SECRET=
```

Everything else lives in `config/config.yml` — chunk sizes, retrieval depth,
model names, ingestion switches, API limits. Nothing is hardcoded; an
environment variable of the same name overrides any key.

## Running in containers

The three app services sit behind the `app` profile. Compose pulls in the
migration job and the backing services through `depends_on`, so this one command
brings up the whole stack:

```powershell
docker compose --profile app up -d api worker web
```

The reading room is then at http://localhost:3000 and the API at
http://localhost:8000.

After changing code, rebuild and restart in one step:

```powershell
docker compose --profile app up -d --build api worker web
```

`api` and `worker` share the `quire-app:latest` image, so that builds it once
for both; `web` has its own.

Restart a single service without rebuilding:

```powershell
docker compose --profile app restart worker
```

Follow its logs:

```powershell
docker compose logs -f worker
```

Stop the three, leaving Postgres, Qdrant, SeaweedFS, LiteLLM and Temporal up:

```powershell
docker compose --profile app stop api worker web
```

## Running from source

Start only the backing services:

```powershell
docker compose up -d postgres qdrant seaweedfs litellm temporal
```

No environment setup is needed beyond `.env`: `config/config.yml` already points
at `localhost`, and every backing service publishes its port on loopback.

Apply migrations:

```powershell
uv run alembic upgrade head
```

Then run each of the three in its own terminal. The API, with reload:

```powershell
uv run uvicorn src.api.main:app --reload --port 8000
```

The worker, which runs ingestion activities:

```powershell
uv run python -m src.temporal.worker
```

The frontend, on http://localhost:5173, proxying `/api` to port 8000:

```powershell
cd web; npm run dev
```

Stop the containerised API first if you run a local one — both bind port 8000:

```powershell
docker compose --profile app stop api
```

## Ports

| Service | Address |
| --- | --- |
| Reading room (nginx) | http://localhost:3000 |
| Reading room (Vite dev) | http://localhost:5173 |
| API | http://localhost:8000 |
| API docs | http://localhost:8000/docs |
| Temporal UI | http://localhost:8080 |
| LiteLLM | http://localhost:4000 |
| Qdrant | http://localhost:6333 |
| SeaweedFS S3 | http://localhost:8333 |
| Postgres | localhost:5432 |

Every port is bound to `127.0.0.1`, so nothing is exposed to the network.

## Tests

`tests/unit` needs no infrastructure at all:

```powershell
uv run pytest tests/unit -q
```

The suite is marked by what it needs — `docling`, `postgres`, `qdrant`, `s3`.
CI runs everything but docling on each platform, then the docling tests once:

```powershell
uv run pytest -q -m "not docling"
```

```powershell
uv run pytest -q -m docling
```

The frontend:

```powershell
cd web; npm test
```

```powershell
cd web; npm run lint
```

## Layout

```
src/
  agent/        retrieval, prompts, answer generation
  api/          routes, auth, SSE helpers
  core/         config loading and shared schemas
  db/           SQLAlchemy models, repositories, object storage
  ingestion/    docling conversion, parsing, chunking, embedding
  temporal/     workflow and activities
migrations/     alembic revisions
tests/          unit (no infrastructure) and integration
web/            React frontend, nginx config, Dockerfile
config/         config.yml and the LiteLLM model list
```

## Notes

- Ingestion is a Temporal workflow with compensating activities, so a failed
  parse or index leaves nothing half-written.
- Formula enrichment is on by default (`ingestion.do_formula_enrichment`).
  Without it docling drops display equations entirely rather than emitting them
  as text, and a paper's maths never gets indexed. It costs a model load on the
  worker.
- A thread carries memory: the last `api.chat_memory_messages` turns go into the
  prompt so a follow-up knows what it refers to. History is not evidence — every
  claim still has to come from the retrieved sources, and citations are stripped
  out of remembered answers so stale source numbers cannot be reused. Retrieval
  itself still runs on the question as typed.
- The agent can place a figure in its answer by writing `[figure:N]`, where N is
  a retrieved source that carries an image. Sources with an image are marked
  "with figure" in the prompt, and a marker naming anything else is dropped.
- Changing a document's parse settings does not reindex it. There is no
  reingest endpoint yet, so delete and upload again.
