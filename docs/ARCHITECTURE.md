# Matsya Architecture

## What is ORCA?

**Matsya** is the user-facing coastal safety and marine decision-support platform (`https://matsya.app`), with its multilingual conversational assistant **Sagar Mitra** (and regional personas such as *Nakhuda*, *Daryasarang*, *Kadal Thunai*, *Kappithan*, *Majhi*, and *Ambiga*).

Under the hood, Matsya is **powered by ORCA** (*Marine EcOsystem Reasoning with Collaborative Agents*) — a deterministic multi-agent orchestration engine that fetches source-backed marine observations, computes vessel-aware heuristic risk profiles, evaluates maritime boundary proximity (EEZ/IMBL), and feeds verified evidence snapshots into the conversational synthesizer so the assistant never fabricates sea readings or emergency contacts.

## System Topology

```mermaid
flowchart LR
  User["Coastal User / Officer / Admin\n(Browser / PWA — matsya.app)"]
  CF["Cloudflare DNS & Email Routing"]
  FE["React 19 + TypeScript + Vite\n(Vercel)"]
  API["FastAPI Backend + ORCA Engine\n(Render — api.matsya.app)"]
  DB["PostgreSQL + PgBouncer\n(Neon)"]
  Email["Resend HTTPS Email API\n(Durable Outbox Worker)"]
  Data["Marine Data Providers\nINCOIS OSF · Open-Meteo · VLIZ EEZ · OSM"]
  AI["Language & AI Services\nGemini · Sarvam AI · Bhashini"]

  User --> CF --> FE
  FE -->|REST + JWT| API
  API --> DB
  API --> Email
  API --> Data
  API --> AI
```

## Core Subsystems

1. **Snapshot-First Marine Evidence (`backend/app/services/marine_snapshot_service.py`)**
   - Every dashboard view, map inspection, and Sagar Mitra chat turn references a canonical, timestamped marine evidence snapshot backed by INCOIS OSF / WaveWatch III and Open-Meteo Marine.
   - Missing sensor fields stay explicitly marked `unavailable` — Matsya never invents wave heights, PFZ coordinates, or safety clearances.

2. **ORCA Collaborative Agents (`backend/app/agents/`)**
   - `intent_agent`: Classifies user queries across 11 Indian languages.
   - `weather_agent`: Fetches live wave, wind, swell, SST, and visibility forecasts with geospatial caching.
   - `risk_agent` & `hazard_agent`: Computes deterministic vessel-class thresholds (`traditional_canoe`, `motorized_gillnetter`, `mechanized_trawler`, `standard`) and proactive rough-sea / gale / swell alerts.
   - `boundary_agent` & `route_agent`: Evaluates proximity to Indian EEZ and International Maritime Boundary Line (IMBL) reference polygons (`data/marine_regions/`).

3. **Identity, Portals & Reliability (`backend/app/services/auth/`, `backend/app/services/health_monitor.py`)**
   - Email + 6-digit OTP verification, Google Sign-In, revocable `device_sessions`, password reset, and RBAC portals for Fishers (`USER`), Coastal Officers (`GOVERNMENT`), and Platform Admins (`SUPER_ADMIN`).
   - Deep `GET`/`HEAD /health` probing API, Neon PostgreSQL, and Resend; 5-minute synthetic login probe; failed-login telemetry and spike alerting.

4. **Async Notifications & Outbox (`backend/app/services/notifications/`)**
   - All security, transactional, product, and admin alert emails are queued in `email_outbox` and delivered asynchronously with retries, deduplication, rate limits, and sandbox mode.
   - Database-backed in-app notification centre (bell) and optional browser `Notification` API alerts for long-running hidden-tab chat answers.

5. **Offline Trip Pack (`frontend/src/lib/orca/offline/`)**
   - Encrypts the latest marine snapshot with AES-GCM into a standalone offline reader served via a scoped service worker for low-connectivity trips.
