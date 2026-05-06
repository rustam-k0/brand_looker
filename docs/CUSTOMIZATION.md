# Customization Guide

Brand Looker is intentionally designed so that an external user can adapt it to a different brand, product, or portfolio case study without rewriting the core logic.

## 1. Define The Brand Profile

The main brand identity lives in `.env`.

Important fields:

- `BRAND_NAME`: primary display name of the monitored brand
- `BRAND_DOMAIN`: official main domain
- `BRAND_VARIANTS`: alternative spellings, spacing, transliterations, or typo-like forms
- `SEARCH_KEYWORDS`: optional explicit queries; if empty, the app generates them from the brand profile
- `ABUSE_TERMS`: suspicious suffixes combined with brand terms
- `KEY_LEAK_INDICATORS`: optional terms for secret-leak or credential-leak discovery

Example:

```env
BRAND_NAME=Acme Cloud
BRAND_DOMAIN=acmecloud.io
BRAND_VARIANTS=acme cloud,acmecloud,akme cloud
ABUSE_TERMS=login,support,free download,apk,site:t.me
```

## 2. Tune The Whitelist

Edit `src/config/whitelist.yaml` so the system knows what is legitimate.

Typical items to add:

- official domains and subdomains
- official Telegram usernames or channels
- legitimate Google Play or App Store identities
- official GitHub owners or repositories
- trusted URLs that may otherwise look suspicious
- known contact emails

This file is critical because it reduces noise and makes the project easier to demonstrate cleanly.

## 3. Enable Only The Collectors You Need

You do not need every integration for the project to be useful.

Choose based on your goal:

- `Google / Brave`: good for phishing, clones, SEO abuse, fake support pages
- `Certificate Transparency`: good for suspicious lookalike domains
- `URLScan`: useful for broader external visibility
- `GitHub`: useful for code leaks, impersonating repos, suspicious mentions
- `Telegram`: useful if your case study includes social or bot impersonation
- `App stores`: useful for fake app listings or mobile-brand abuse
- `Typosquatting`: useful even without external APIs

## 4. Make The Dashboard Fit Your Workflow

The React app is already organized around an operator workflow:

- review findings
- group them into cases
- inspect target details
- manage whitelist entries
- edit complaint templates

If you want to adapt the UI for another use case, the easiest places to start are:

- `frontend/src/views/`
- `frontend/src/components/`
- `frontend/src/api/client.ts`

## 5. Adapt Complaint Workflows

The complaint generation layer is one of the most reusable parts of the repository.

You can tailor it by changing:

- complaint templates stored through the app
- legal entity directory entries
- escalation rules
- placeholder fields
- optional LLM enrichment settings

This means the project can be repositioned from a simple "monitoring dashboard" into a more end-to-end "detection-to-action" workflow.

## 6. Reframe It For Your Portfolio

If you are using the repo as a portfolio project, focus on explaining:

- why multiple weak signals are better than one isolated API
- where deterministic logic is safer than blind LLM usage
- how the system stores state over time instead of producing one-off results
- why human-in-the-loop triage still matters in abuse detection

That framing makes the project read like applied AI engineering rather than a generic CRUD app with an LLM attached.

## Suggested Customization Order

1. Set the brand profile in `.env`.
2. Update `src/config/whitelist.yaml`.
3. Decide which collectors matter for your demo.
4. Seed or edit complaint templates.
5. Run scans and review the dashboard.
6. Tighten UI copy and screenshots for portfolio presentation.
