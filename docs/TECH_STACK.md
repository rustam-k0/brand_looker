# Tech Stack

This file exists so a reader can understand the technical choices quickly without digging through source code.

## Backend

- `Python 3.11`
- `FastAPI` for HTTP APIs
- `Typer` for CLI operations
- `SQLAlchemy asyncio` for persistence
- `Pydantic Settings` for environment-based configuration
- `APScheduler` for recurring scan orchestration
- `httpx` for external HTTP requests

## AI And Automation

- `Playwright` for page rendering and screenshots
- OpenAI-compatible LLM integration for optional enrichment and classification
- Claude-compatible headless extraction hooks for deeper target discovery workflows

## Frontend

- `React 19`
- `TypeScript`
- `Vite`
- `TinyMCE` for rich-text editing in complaint/template workflows

## Data Sources

The system can integrate with:

- Google Custom Search
- Brave Search
- URLScan.io
- GitHub
- Google Play
- Apple App Store
- Telegram
- generated typosquatting candidates
- certificate transparency feeds

## Persistence

- `SQLite` by default for local-first usage
- PostgreSQL migration path for more serious deployment scenarios

## Testing And Quality

- `pytest`
- `pytest-asyncio`
- `Ruff`
- TypeScript compilation through the frontend build pipeline

## Why These Choices Make Sense

- `FastAPI + Typer` gives both API and CLI ergonomics in one Python codebase.
- `SQLAlchemy` supports growth from local demo to more production-like data handling.
- `Playwright` makes target validation more realistic than plain HTML fetching.
- `React + Vite` keeps the frontend modern but lightweight.
- OpenAI-compatible integration keeps the AI layer flexible instead of locking the project to one vendor.
