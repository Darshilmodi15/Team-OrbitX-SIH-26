# Matsya *(powered by ORCA)*

Source-backed coastal safety, sea-condition intelligence, and multilingual marine decision support for India's coastal communities.

- **Live App:** https://matsya.app
- **API Status:** https://api.matsya.app/health
- **Contact & Support:** [support@matsya.app](mailto:support@matsya.app)

---

## Screenshots

| Landing Page | Coastal Dashboard & Sea Conditions |
| :---: | :---: |
| ![Matsya landing page](docs/images/01-landing.jpg) | ![Matsya dashboard and sea conditions](docs/images/02-dashboard.jpg) |

| Sagar Mitra Multilingual Assistant | Dark Mode — Services & Emergency SOS |
| :---: | :---: |
| ![Sagar Mitra conversational assistant](docs/images/03-assistant.jpg) | ![Matsya dark mode emergency services and SOS](docs/images/04-services-dark.jpg) |

---

## What Matsya Does

Small-scale fishers and coastal operators often have to piece together wave forecasts, wind warnings, maritime boundaries, and emergency contacts from scattered English-only bulletins. **Matsya** brings those signals into one accessible web app in **11 Indian languages** (English, Hindi, Gujarati, Marathi, Tamil, Telugu, Malayalam, Bengali, Kannada, Odia, and Punjabi):

- **Sea Conditions & Vessel-Aware Risk:** Combines INCOIS OSF / WaveWatch III wave and wind forecasts with Open-Meteo Marine fields (swell, gusts, SST, visibility, 12-hour trend) and evaluates deterministic thresholds by vessel class (*traditional canoe*, *motorized gillnetter*, *mechanized trawler*).
- **Sagar Mitra Conversational Assistant:** Answers safety and weather questions in text or voice using regional personas (*Sagar Mitra*, *Nakhuda*, *Daryasarang*, *Kadal Thunai*, *Kappithan*, *Majhi*, *Ambiga*). Every reply is grounded strictly in the active location's live snapshot, with an expandable reasoning trace and polite misuse guardrails.
- **Interactive Coast Map & Boundary Awareness:** Leaflet coastal map with light/dark themes, coastal place search, VLIZ Indian EEZ / maritime boundary overlays, proximity alerts, and encrypted offline trip packs for low-connectivity trips.
- **Alerts, Emergency Directory & SOS Logging:** Official advisories, one-tap Indian emergency numbers (**112** National Emergency, **1554** Indian Coast Guard, **1093** Coastal Police), explicit-consent live GPS sharing, and SOS distress logging for coastal officers.
- **Accessibility & Reliability:** Dedicated light/dark theme toggle, text-size control (`T`), in-app notification bell, async email outbox with user notification preferences, deep `/health` monitoring, and role-gated Officer (`/officer`) and Admin (`/admin`) portals.

---

## Built Today vs. Planned

| Status | Capability |
|---|---|
| **Built today** | Live web app (`matsya.app`) and FastAPI backend (`api.matsya.app`) on Neon PostgreSQL with PgBouncer pooling |
| **Built today** | Email + 6-digit OTP verification, Google Sign-In, password reset, revocable server-side sessions, and RBAC portals (`USER`, `GOVERNMENT`, `SUPER_ADMIN`) |
| **Built today** | Live INCOIS OSF + Open-Meteo Marine snapshots, vessel-class heuristic risk profiles, and proactive wave/wind/swell hazard alerts |
| **Built today** | VLIZ Indian EEZ & maritime boundary overlays, coastal place search, explicit-consent live GPS sharing, and SOS distress recording |
| **Built today** | Sagar Mitra multilingual AI chat (11 languages), voice STT/TTS (Sarvam AI / Bhashini), reasoning trace, chat misuse guardrails, and hidden-tab browser notifications |
| **Built today** | Encrypted AES-GCM offline trip pack + scoped service-worker reader |
| **Built today** | Async email outbox worker (Resend), user notification preferences, in-app notification centre, deep `/health` check, failed-login telemetry, and 5-minute synthetic login monitoring |
| **Planned** | Live authenticated INCOIS Potential Fishing Zone (PFZ) point ingestion (UI explicitly shows *unavailable* today rather than fabricating zones) |
| **Planned** | Authenticated ISRO MOSDAC / Oceansat-3 satellite chlorophyll & thermal-front raster ingestion (`mosdac_service.py` reports `NOT_IMPLEMENTED` until connected) |
| **Planned** | Direct rescue dispatch integration with MRCC / Coast Guard systems (today SOS logs a structured record and prompts users to dial `112` / `1554`) |
| **Planned** | Native mobile background GPS tracking when the screen is locked and full Web Push delivery for closed-browser alerts |

---

## Architecture

Under the hood, Matsya is **powered by ORCA** — a deterministic multi-agent orchestration engine that retrieves source-backed marine snapshots, runs vessel-aware risk and boundary agents, and grounds Sagar Mitra's responses in verified evidence. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for details.

```mermaid
flowchart LR
  User["Coastal User / Officer / Admin\n(Browser / PWA — matsya.app)"]
  CF["Cloudflare\nDNS & Email Routing"]
  FE["React 19 + TypeScript + Vite\n(Vercel)"]
  API["FastAPI + ORCA Engine\n(Render — api.matsya.app)"]
  DB["PostgreSQL + PgBouncer\n(Neon)"]
  Email["Resend HTTPS Email\n(Async Outbox Worker)"]
  Marine["INCOIS OSF · Open-Meteo\nVLIZ EEZ · OpenStreetMap"]
  AI["Gemini · Sarvam AI · Bhashini"]

  User --> CF --> FE
  FE -->|REST + JWT| API
  API --> DB
  API --> Email
  API --> Marine
  API --> AI
```

---

## Tech Stack

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, TanStack Query, Leaflet, Lucide React, Driver.js, Vitest, Playwright, Oxlint — hosted on **Vercel** (`matsya.app`).
- **Backend:** FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0 (`Mapped`), Alembic, Psycopg 3, HTTPX, Shapely, Bcrypt, Pytest — hosted on **Render** (`api.matsya.app`).
- **Data & Infrastructure:** **Neon** (managed PostgreSQL with PgBouncer), **Resend** (transactional/security email + delivery webhooks), **Cloudflare** (DNS & email routing).

---

## Data Sources & Attributions

| Provider | Role | License / Terms |
|---|---|---|
| **INCOIS** (Indian National Centre for Ocean Information Services) | Ocean State Forecast (OSF / WaveWatch III) wave & wind forecasts, PFZ sector taxonomy | Public Indian government ocean service ([incois.gov.in](https://incois.gov.in)) |
| **Open-Meteo** | Supplemental marine swell, gusts, SST, ocean currents, and coastal weather forecasts | [CC BY 4.0](https://open-meteo.com/en/terms) (non-commercial) |
| **VLIZ Marine Regions** | Indian EEZ (`MRGID 8480`) and maritime boundary reference GeoJSON polygons | [CC BY 4.0](https://www.marineregions.org) |
| **Natural Earth** | Coastline geographic reference data | [Public Domain](https://www.naturalearthdata.com) |
| **OpenStreetMap Contributors** | Interactive base map tiles and Nominatim place search | [ODbL](https://www.openstreetmap.org/copyright) |

*(ECMWF direct feeds and ISRO MOSDAC live granules are not currently ingested.)* Full provenance details are documented in [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) and [NOTICE](NOTICE).

---

## Run Locally & Run Tests

### Backend (FastAPI)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # Add local keys (SQLite is used automatically if DATABASE_URL is unset)
python -m alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### Frontend (React + Vite)

```bash
cd frontend
npm install
cp .env.example .env            # Set VITE_API_BASE_URL=http://127.0.0.1:8000
npm run dev                     # http://localhost:5173
```

### Tests & Linters

```bash
# Backend pytest suite
cd backend && .venv/bin/python -m pytest -q

# Frontend lint, typecheck, production build, and unit tests
cd frontend && npm run lint && npm run build && npm test

# Frontend mobile E2E checks (Playwright)
cd frontend && npm run test:e2e
```

See [docs/SETUP.md](docs/SETUP.md) for Google Sign-In and optional provider configuration, [docs/API_OVERVIEW.md](docs/API_OVERVIEW.md) for REST endpoints, [docs/DEPLOY.md](docs/DEPLOY.md) for deployment, and [docs/MONITORING.md](docs/MONITORING.md) for uptime monitoring.

---

## Project Structure

```text
.
├── backend/
│   ├── alembic/               # PostgreSQL / SQLite schema migrations
│   ├── app/
│   │   ├── agents/            # ORCA weather, risk, hazard, boundary, route & intent agents
│   │   ├── core/              # Brand constants, phone normalization
│   │   ├── data/              # INCOIS, Open-Meteo, geofence & PFZ providers + cache
│   │   ├── db/                # SQLAlchemy 2.0 models, session pooling & Base
│   │   ├── routers/           # FastAPI REST routers (auth, chat, location, emergency, admin, ...)
│   │   └── services/          # Auth, language/voice, notifications outbox, health monitor
│   ├── scripts/               # Synthetic monitor, outage recovery & live verification scripts
│   ├── seed/                  # Idempotent baseline data & env-gated account seeding
│   └── tests/                 # Pytest unit & integration test suite
├── data/marine_regions/       # VLIZ Indian EEZ & maritime boundary GeoJSON reference layers
├── docs/                      # Architecture, setup, data sources, API overview, deploy & screenshots
├── frontend/
│   ├── e2e/                   # Playwright mobile & notification centre E2E tests
│   ├── public/                # PWA icons, favicons, manifest, OG image, robots & sitemap
│   └── src/                   # React 19 pages, components, 11-language i18n, offline trip pack & tests
├── LICENSE
├── NOTICE
└── SECURITY.md
```

---

## Limitations & Disclaimer

**Matsya supports decisions and is not an official warning service.**

- Marine forecasts, heuristic risk levels, and maritime boundary overlays are decision-support aids and **not** navigational clearance or legal maritime boundary determinations.
- Always follow official **IMD**, **INCOIS**, and **Indian Coast Guard** broadcasts before sailing.
- Recording an SOS in Matsya does **not** directly dispatch rescue boats or emergency responders — in an emergency, dial **112** (National Emergency), **1554** (Indian Coast Guard), or **1093** (Coastal Police), or transmit on **VHF Channel 16**.

---

## License & Contact

Copyright (c) 2026 Team Matsya. All rights reserved. Source is available for evaluation. See [LICENSE](LICENSE), [NOTICE](NOTICE), and [SECURITY.md](SECURITY.md).

Questions, appeals, or security reports: **[support@matsya.app](mailto:support@matsya.app)**
