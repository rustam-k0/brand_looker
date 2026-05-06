# Architecture Overview

Brand Looker is structured as a pipeline from signal collection to operator review and enforcement preparation.

## High-Level Flow

```text
Collectors
  -> Findings in database
  -> Triage and case management
  -> Confirmed target evaluation
  -> Metadata enrichment and URL discovery
  -> Complaint draft generation
  -> Operator editing and follow-up
```

## Main Layers

## 1. Collectors

Location: `src/collectors/`

Collectors gather candidate abuse signals from public search and discovery surfaces:

- search engines
- certificate transparency
- URLScan
- GitHub
- Telegram
- mobile app stores
- generated typosquatting variants

This layer is intentionally modular so new data sources can be added without changing the rest of the application.

## 2. Storage And Domain Model

Location: `src/storage/`

The SQLAlchemy layer stores more than just raw findings. It also models:

- cases
- whitelist entries
- scan history
- target evaluation runs
- metadata versions
- target URLs and URL observations
- complaints and complaint-template relationships

That gives the project a stronger "operations system" shape than a typical scraper demo.

## 3. API And CLI

Locations:

- `src/api/`
- `src/main.py`

The project exposes both:

- a FastAPI application for the dashboard and programmatic workflows
- a Typer CLI for local operations, scans, exports, initialization, and inspection

This makes the repo easier to demo, automate, and extend.

## 4. Evaluator

Location: `src/evaluator/`

This is one of the most interesting subsystems in the project.

The evaluator does not rely on a single model call. Instead, it combines:

- canonical target URL selection
- browser rendering
- meaningfulness checks on rendered content
- page-text hashing to detect change over time
- screenshot capture for active entries
- metadata collection
- target URL discovery and merge logic
- optional AI-based target classification

This hybrid approach is a strong example of practical AI engineering because the LLM is a component inside a broader deterministic system, not the whole system.

## 5. Processing And Enforcement Prep

Location: `src/processors/`

The processors handle logic that converts raw findings into more useful operational assets:

- deduplication
- whitelist filtering
- legal-entity lookup
- placeholder-aware complaint generation

The complaint generation pipeline is especially notable because it resolves recipients from multiple data sources and can optionally enrich draft text with an OpenAI-compatible endpoint.

## 6. Scheduling

Location: `src/scheduler/`

Scheduled jobs allow the project to behave more like a monitoring tool than a one-shot script. Scans can run on an interval and feed the same database-backed review workflow.

## 7. Frontend

Location: `frontend/`

The React dashboard supports:

- dashboard statistics
- triage
- case review
- whitelist management
- complaint template editing
- finding detail views

The frontend is intentionally lightweight and task-oriented, which fits the project's operational use case well.

## Repository Structure

```text
src/
  api/         FastAPI routes and request/response models
  collectors/  External signal sources and candidate discovery
  config/      Environment-driven settings and whitelist config
  evaluator/   Browser evaluation, metadata, classifiers, URL discovery
  processors/  Deduplication, whitelist logic, complaint generation
  scheduler/   Background scan orchestration
  storage/     Database setup and domain models

frontend/
  src/
    components/  Reusable UI building blocks
    views/       Main operator screens
    hooks/       Data-fetching and interaction hooks
    api/         Frontend API client
```

## Why This Architecture Works Well For A Portfolio

- It shows clear separation between ingestion, evaluation, storage, and UX.
- It demonstrates that AI features are integrated thoughtfully into workflows.
- It includes both product-facing and operator-facing concerns.
- It is easy to explain in an interview because the data flow is concrete and grounded.
