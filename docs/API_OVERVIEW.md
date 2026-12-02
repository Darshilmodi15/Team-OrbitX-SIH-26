# Matsya API Overview

- **Production Base URL:** `https://api.matsya.app`
- **Interactive OpenAPI Docs (local/dev):** `http://127.0.0.1:8000/docs`
- **Authentication:** Bearer JWT (`Authorization: Bearer <access_token>`) backed by revocable server-side `device_sessions`.

## Key Endpoint Groups

| Group | Endpoints | Purpose |
|---|---|---|
| **Health & Reliability** | `GET/HEAD /health`, `POST /api/health/synthetic-check` | Deep API, Neon PostgreSQL, and Resend checks plus 5-minute synthetic login monitoring |
| **Authentication & Sessions** | `POST /api/auth/register`, `POST /api/auth/verify-email`, `POST /api/auth/resend-verification`, `POST /api/auth/login`, `POST /api/auth/portal-login`, `POST /api/auth/google`, `POST /api/auth/logout`, `POST /api/auth/forgot-password`, `POST /api/auth/reset-password`, `GET/DELETE /api/auth/sessions` | Account registration with 6-digit OTP verification, login, Google Sign-In, password reset, session management, and portal RBAC |
| **User Profile & Preferences** | `GET/PUT /api/user/profile`, `GET/PATCH /api/notifications/preferences`, `DELETE /api/user/account` | Language, vessel class, notification muting (product emails only), browser notification toggle, and account deletion |
| **Marine Intelligence & Map** | `GET /api/marine/snapshot`, `GET /api/intelligence/summary`, `GET /api/marine-boundaries/eez`, `GET /api/marine-boundaries/international`, `GET /api/pfz`, `POST /api/location/validate`, `POST /api/location/live/start`, `POST /api/location/live/update`, `POST /api/location/live/stop` | Source-backed sea conditions, vessel-aware risk assessment, VLIZ EEZ/IMBL layers, coastal validation, and explicit-consent live GPS sharing |
| **Sagar Mitra Assistant & Voice** | `POST /api/chat`, `GET/POST/DELETE /api/conversations`, `POST /api/voice/stt`, `POST /api/voice/tts`, `GET /api/languages` | Snapshot-grounded multilingual AI chat with misuse guardrails, reasoning trace, and Indian language voice I/O |
| **Alerts, Services & SOS** | `GET /api/notifications`, `POST /api/notifications/{id}/read`, `GET /api/government/announcements`, `GET /api/emergency/contacts`, `POST /api/emergency/sos`, `POST /api/feedback` | In-app notification bell, official advisories, Coast Guard/emergency directory, SOS distress logging, and user feedback |
| **Officer & Admin Portals** | `GET /api/officer/*`, `GET /api/admin/overview`, `GET /api/admin/failed-logins`, `GET/PATCH /api/admin/users/*`, `POST /api/webhooks/resend` | Role-gated coastal officer triage, admin telemetry, failed-login monitoring, and Resend delivery webhooks |

For production deployment steps and required environment variables, see [DEPLOY.md](DEPLOY.md) and [MONITORING.md](MONITORING.md).
