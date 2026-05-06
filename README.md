# Brand Looker

Brand Looker helps teams collect suspicious brand abuse signals, review them in one place, and prepare complaint drafts for follow-up.

The project includes:

- a FastAPI backend for collection, triage, storage, and complaint workflows;
- a React dashboard for reviewing findings, managing cases, and editing templates;
- configurable brand and whitelist settings so the same codebase can be reused for different organizations.

![Brand Looker dashboard overview](docs/images/overview-dashboard.png)

*Overview dashboard with findings volume, triage status, source mix, and threat distribution.*

## What It Does

Brand Looker covers the full workflow from discovery to action:

1. Collect suspicious domains, pages, apps, and other public signals.
2. Store findings, screenshots, metadata, whitelist rules, cases, and draft complaints.
3. Let operators review findings, adjust status and severity, and capture follow-up details.
4. Generate editable complaint templates for different recipient types.

## Main Features

- `Config-driven setup`: brand identity, domains, and whitelist rules are managed through configuration.
- `Review workflow`: findings can be triaged, confirmed, grouped into cases, and tracked over time.
- `Complaint templates`: reusable templates help standardize outreach to registrars, hosts, platforms, and direct contacts.
- `Browser-based evidence`: rendered pages and screenshots can be captured for review and recordkeeping.

## Interface

### Findings

Operators can move through a queue of findings, inspect evidence, update metadata, and set the next action.

![Brand Looker finding detail view](docs/images/findings-detail.png)

*Finding review workspace with queue navigation, screenshot evidence, metadata editing, and recipient targeting.*

### Templates

The template library keeps complaint text reusable and easy to adapt to different recipient categories.

![Brand Looker complaint templates](docs/images/templates-list.png)

*Template library for managing complaint presets and recipient-aware enforcement flows.*

## Tech Stack

- `Backend`: Python 3.11, FastAPI, SQLAlchemy, Pydantic Settings, Typer, APScheduler
- `Frontend`: React 19, TypeScript, Vite
- `Evaluation`: Playwright, browser rendering, metadata extraction, optional external model endpoints
- `Storage`: SQLite by default, with PostgreSQL migration scripts included
- `Quality`: pytest, Ruff

## Quick Start

### 1. Backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python src/main.py init
python src/main.py serve --schedule
```

The API runs at `http://127.0.0.1:8000`.

### 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

The dashboard runs at `http://127.0.0.1:5173`.

Set `frontend/.env` so `VITE_API_KEY` matches the backend `API_KEY`.

### 3. Minimal Configuration

```env
API_KEY=change_me
BRAND_NAME=ExampleBrand
BRAND_DOMAIN=example.com
```

Additional collectors can be enabled one by one as needed.

## Adapting The Project

To reuse the project for another brand or organization:

1. Set `BRAND_NAME`, `BRAND_DOMAIN`, and optional `BRAND_VARIANTS` in `.env`.
2. Update `src/config/whitelist.yaml` with official domains, accounts, apps, and URLs.
3. Add only the collector credentials you plan to use.
4. Review legal entity records and complaint templates for your workflow.

## Repository Layout

```text
.
├── src/
│   ├── api/           # FastAPI routes for findings, cases, templates, complaints, auth
│   ├── collectors/    # External signal collection
│   ├── config/        # Environment settings and whitelist config
│   ├── evaluator/     # Page evaluation, metadata, and URL discovery
│   ├── processors/    # Deduplication, whitelist logic, complaint generation
│   ├── scheduler/     # Scheduled scans and orchestration
│   └── storage/       # SQLAlchemy models and DB setup
├── frontend/          # React dashboard
├── scripts/           # Setup, migration, and utility scripts
├── tests/             # Automated tests
└── docs/              # Additional documentation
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

Install Playwright browsers for screenshot and rendered-page evaluation:

```bash
playwright install chromium
```

## Documentation

- [Quick Start](docs/QUICKSTART.md)
- [Customization Guide](docs/CUSTOMIZATION.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Tech Stack](docs/TECH_STACK.md)

## Notes

- Example screenshots in this repository use sample or redacted data.
- Keep secrets only in local `.env` files.
- Local databases, screenshots, caches, and build artifacts should remain untracked.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
