# Crawling Agent

Crawling Agent collects technology and AI news from RSS feeds and GDELT, normalizes and deduplicates articles, stores them in SQLite, and exposes the results through a FastAPI web UI and JSON API.

## System Overview

The system has two main runtime processes:

- **Worker**: loads configured sources, fetches articles through the matching adapter, normalizes candidates, deduplicates them, stores new articles, and records crawl run statistics.
- **Web/API**: reads from SQLite and provides HTML pages plus JSON endpoints for articles, sources, crawl runs, run steps, logs, and manual crawl triggering.

Processing flow:

```text
config/sources.yaml
        |
        v
RSS/GDELT adapters
        |
        v
Article candidates
        |
        v
Normalize + deduplicate
        |
        v
SQLite storage
        |
        v
FastAPI UI/API
```

## Main Components

```text
agents/crawling_agent/
  api/             FastAPI app, JSON endpoints, and HTML routes
  config/          Runtime settings and source config loading
  domain/          Shared dataclasses used across layers
  extraction/      URL normalization, content hashes, and extraction hooks
  ingestion/       RSS and GDELT source adapters
  observability/   Logging helpers
  storage/         SQLite schema, connection, and repository layer
  web/             HTML templates and static assets
  worker/          Crawl runner for scheduled or one-shot execution
```

## Data And Configuration

- `.env`: local runtime settings, copied from `settings.example.env`.
- `config/sources.yaml`: real source list used by the worker.
- `config/sources.example.yaml`: source configuration template.
- `data/crawling_agent.sqlite3`: local SQLite database created by initialization or runtime.

Core settings:

```text
DATABASE_PATH=data/crawling_agent.sqlite3
SOURCES_PATH=config/sources.yaml
CRAWL_INTERVAL_SECONDS=1800
HTTP_TIMEOUT_SECONDS=20
HTTP_USER_AGENT=CrawlingAgent/0.1 (+local)
LOG_LEVEL=INFO
```

## Setup

```powershell
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe -m pip install -e .
Copy-Item settings.example.env .env
Copy-Item config\sources.example.yaml config\sources.yaml
.\scripts\doctor.ps1
.\scripts\init-db.ps1
```

## Run

Start the web UI and API:

```powershell
.\scripts\run-web.ps1
```

The web app defaults to `http://127.0.0.1:8000`. If the port is already in use, the script tries the next available port.

Start the scheduled worker:

```powershell
.\scripts\run-worker.ps1
```

Run one crawl cycle and exit:

```powershell
.\scripts\run-worker.ps1 -Once
```

The worker reports progress for database initialization, source loading, per-source fetches, candidate counts, inserted articles, duplicates, errors, final run status, and the next scheduled run.

## Web And API

HTML pages:

- `/`: article list with keyword/source/language/tag filters.
- `/articles/{article_id}`: article detail.
- `/sources`: configured sources.
- `/runs`: crawl run history.
- `/runs/{run_id}`: run detail with steps and logs.

JSON API:

- `GET /api/articles`
- `GET /api/articles/{article_id}`
- `GET /api/sources`
- `GET /api/runs`
- `GET /api/runs/{run_id}`
- `POST /api/crawl/trigger`

## Add Sources

Edit `config/sources.yaml` to add or disable sources:

```yaml
sources:
  - id: techcrunch_ai
    name: TechCrunch AI
    type: rss
    url: https://techcrunch.com/category/artificial-intelligence/feed/
    enabled: true
    tags: ["technology", "ai"]
    language: en

  - id: gdelt_ai_tech
    name: GDELT AI Technology
    type: gdelt
    query: '("artificial intelligence" OR "generative AI" OR "machine learning")'
    enabled: true
    max_records: 10
    retries: 2
    backoff_seconds: 20
    tags: ["gdelt", "ai", "technology"]
    language: en
```

`type: rss` sources require `url`. `type: gdelt` sources require `query`; `max_records`, `retries`, and `backoff_seconds` control request volume and retry behavior.

## Tests

```powershell
venv\Scripts\python.exe -m unittest discover -s tests
```
