# Local Setup & Development Guide

## Prerequisites

- **Python** 3.11+
- **Node.js** 20+ and **npm** 10+
- *(Optional)* PostgreSQL 15+ (Neon or local) — SQLite (`backend/orca_dev.db`) is used automatically if `DATABASE_URL` is unset.

## 1. Backend Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` with your local keys (minimum for basic local login + maps: `JWT_SECRET_KEY`; add `GEMINI_API_KEY`, `SARVAM_API_KEY`, and `RESEND_API_KEY` for full AI chat, voice, and email features).

Run database migrations and start the API:

```bash
python -m alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs` and health status at `http://127.0.0.1:8000/health`.

## 2. Frontend Setup

```bash
cd frontend
npm install
cp .env.example .env
```

Set `VITE_API_BASE_URL=http://127.0.0.1:8000` in `frontend/.env`, then start the dev server:

```bash
npm run dev
```

Open `http://localhost:5173`.

## 3. Google Sign-In Configuration (Optional)

1. Create an OAuth 2.0 Web Client ID in Google Cloud Console.
2. Add your authorized JavaScript origins (`https://matsya.app`, `http://localhost:5173`).
3. Set `VITE_GOOGLE_CLIENT_ID` in `frontend/.env` (and Vercel) and `GOOGLE_CLIENT_ID` in `backend/.env` (and Render).
4. The backend verifies token signature, expiry, issuer, audience, and verified email via `google-auth` before binding `google_subject` to a user record.

## 4. Running Tests & Linters

```bash
# Backend unit & integration tests
cd backend && .venv/bin/python -m pytest -q

# Frontend linter, typecheck, production build, and unit tests
cd frontend && npm run lint && npm run build && npm test

# Frontend mobile E2E suite (Playwright)
cd frontend && npm run test:e2e
```
