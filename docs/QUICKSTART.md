# Quick Start

This guide is for someone who wants to run the project locally with minimal setup and understand the main moving parts quickly.

## What You Need

- Python `3.11+`
- Node.js `18+`
- `npm`
- Optional: Playwright browser binaries for screenshot and page-rendering features

## Backend Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python src/main.py init
python src/main.py serve --schedule
```

The API starts on `http://127.0.0.1:8000` by default.

## Frontend Setup

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

The dashboard starts on `http://127.0.0.1:5173` by default.

Set `frontend/.env` so `VITE_API_KEY` matches the backend `API_KEY`.

## Minimal Configuration

The smallest useful `.env` looks like this:

```env
API_KEY=change_me
BRAND_NAME=ExampleBrand
BRAND_DOMAIN=example.com
```

Everything else is optional and can be added collector by collector.

## First Useful Commands

Initialize local storage:

```bash
python src/main.py init
```

Run one collector:

```bash
python src/main.py scan --collector google
```

Run all configured collectors:

```bash
python src/main.py scan --collector all
```

Inspect results:

```bash
python src/main.py findings
python src/main.py stats
```

## Optional Integrations

The project supports optional API keys for:

- Google Custom Search
- Brave Search
- GitHub
- URLScan.io
- Telegram
- OpenAI-compatible LLM endpoints

You can leave unused integrations empty.

## Optional Browser Features

Page screenshots and rendered-page evaluation depend on Playwright. If those features are important for your local run, install the browser once after dependencies:

```bash
playwright install chromium
```

## Common Development Checks

```bash
python -m pytest
ruff check .
cd frontend && npm run build
```

## Where To Go Next

- [Customization Guide](CUSTOMIZATION.md)
- [Architecture Overview](ARCHITECTURE.md)
- [Tech Stack](TECH_STACK.md)
