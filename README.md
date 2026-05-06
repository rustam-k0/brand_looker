# Brand Looker

Brand Looker is an open-source, brand-neutral workbench for finding suspicious brand abuse signals, reviewing them in a dashboard, and preparing enforcement-ready complaint drafts.

It is built to be useful in two ways:

- as a reusable starter for brand protection and trust-and-safety workflows;
- as a portfolio project that demonstrates practical AI engineering around messy real-world signals.

![Brand Looker dashboard overview](docs/images/overview-dashboard.png)

*Overview dashboard with findings volume, triage status, source mix, and threat distribution.*

## What The Product Does

Brand Looker takes a finding from discovery to action:

1. Collect suspicious domains, pages, apps, and public signals from multiple sources.
2. Store findings, screenshots, metadata, whitelist rules, cases, and complaint drafts in one system.
3. Let an operator triage findings, confirm threats, enrich metadata, and track status changes.
4. Generate editable complaint templates that help move from monitoring to enforcement.

This makes the repo more than a scraper demo. It is an end-to-end operator workflow.

## Why It Stands Out

- `Brand-neutral by design`: brand identity, domains, and whitelist rules are driven by configuration rather than hardcoded assumptions.
- `Hybrid evaluation pipeline`: browser rendering, metadata extraction, deterministic checks, and optional LLM-assisted classification work together.
- `Operational UX`: the project includes a real dashboard for review, case handling, whitelisting, and template management.
- `Portfolio-friendly scope`: the codebase shows backend APIs, scheduled jobs, storage design, frontend UX, and AI-assisted enrichment in one coherent system.

## Product Tour

### Findings Review

Operators can move through a queue of suspicious findings, review screenshots and metadata, assign severity, update status, and attach recipient details for follow-up.

![Brand Looker finding detail view](docs/images/findings-detail.png)

*Finding review workspace with queue navigation, screenshot evidence, metadata editing, and recipient targeting.*

### Complaint Templates

The template system helps turn confirmed findings into reusable enforcement workflows. Different template types can be mapped to different recipient categories such as hosting providers, platforms, registrars, or direct contacts.

![Brand Looker complaint templates](docs/images/templates-list.png)

*Template library for managing complaint presets and recipient-aware enforcement flows.*

## Tech Stack

- `Backend`: Python 3.11, FastAPI, SQLAlchemy, Pydantic Settings, Typer, APScheduler
- `Frontend`: React 19, TypeScript, Vite
- `Automation and evaluation`: Playwright, browser rendering, metadata extraction, optional OpenAI-compatible endpoints
- `Storage`: SQLite by default, PostgreSQL migration path included
- `Quality`: pytest, Ruff

## Fast Start

### 1. Backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python src/main.py init
python src/main.py serve --schedule
```

The API runs at `http://127.0.0.1:8000` by default.

### 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

The dashboard runs at `http://127.0.0.1:5173` by default.

Set `frontend/.env` so `VITE_API_KEY` matches the backend `API_KEY`.

### 3. Minimal Configuration

The smallest useful `.env` looks like this:

```env
API_KEY=change_me
BRAND_NAME=ExampleBrand
BRAND_DOMAIN=example.com
```

Everything else can be enabled collector by collector.

## Adapt It To Your Own Brand

To reuse the project for another organization or product:

1. Set `BRAND_NAME`, `BRAND_DOMAIN`, and optional `BRAND_VARIANTS` in `.env`.
2. Add official domains, accounts, apps, and URLs to `src/config/whitelist.yaml`.
3. Add only the collector API keys you actually need.
4. Update legal entities and complaint templates to match your workflow.

The repo is intentionally usable without real production data, which makes it suitable for demos, experimentation, and portfolio presentation.

## Repository Guide

```text
.
├── src/
│   ├── api/           # FastAPI routes for findings, cases, templates, complaints, auth
│   ├── collectors/    # Search, CT, URLScan, GitHub, app store, Telegram, typosquatting inputs
│   ├── config/        # Environment settings and whitelist config
│   ├── evaluator/     # Browser-based evaluation, metadata, URL discovery, AI hooks
│   ├── processors/    # Deduplication, whitelist logic, complaint generation
│   ├── scheduler/     # Scheduled scans and orchestration
│   └── storage/       # SQLAlchemy models and DB setup
├── frontend/          # React dashboard for review and template operations
├── scripts/           # Setup, migration, and utility scripts
├── tests/             # API, evaluator, template, and workflow tests
└── docs/              # Setup, architecture, stack, and customization notes
```

## Common Commands

```bash
python src/main.py scan --collector all
python src/main.py findings
python src/main.py stats
python -m pytest
ruff check .
cd frontend && npm run build
```

Seed generic complaint templates:

```bash
python scripts/populate_templates.py
```

Install Playwright browsers if you want screenshot and rendered-page evaluation features locally:

```bash
playwright install chromium
```

## Documentation

- [Quick Start](docs/QUICKSTART.md)
- [Customization Guide](docs/CUSTOMIZATION.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Tech Stack](docs/TECH_STACK.md)

## Open-Source Notes

- Example screenshots in this repo use sample or redacted data.
- Secrets should live only in local `.env` files.
- Local databases, screenshots, build artifacts, caches, and browser data should remain untracked.

## License

Choose and add a license before publishing publicly. `MIT` and `Apache-2.0` are both reasonable portfolio-friendly options.
