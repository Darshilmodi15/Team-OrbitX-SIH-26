# Matsya External Monitoring & Synthetic Login Setup (I1)

This guide explains how to configure external uptime monitoring and the 5-minute synthetic login check for Matsya (`https://api.matsya.app`) without storing any secrets in git.

## 1. Deep `/health` Endpoint Contract

`GET https://api.matsya.app/health` verifies three subsystems:
1. **API** (`checks.api.status == "ok"`)
2. **Database / Neon PostgreSQL** (`SELECT 1` connectivity + latency in ms + whether a pooled Neon endpoint is used)
3. **Email Provider** (`Resend` configuration and cached 60-second live reachability check in production)

- Returns **HTTP `200 OK`** with `{"status": "healthy", "login_available": true, ...}` when all required checks pass.
- Returns **HTTP `503 Service Unavailable`** with `status: "unhealthy"` or `"degraded"` when the database or production email provider fails.

---

## 2. External Uptime Monitor Setup (Pick UptimeRobot OR Better Stack)

### Option A — UptimeRobot (Free tier supports 5-minute HTTP & Keyword monitors)
1. Create a free account at `https://uptimerobot.com` and add your alert email (e.g. `darshil@matsya.app`) under **Alert Contacts**.
2. Create **Monitor 1 (API + DB + Email Deep Health):**
   - **Monitor Type:** Keyword
   - **Friendly Name:** `Matsya API Deep Health`
   - **URL:** `https://api.matsya.app/health`
   - **Keyword:** `"status":"healthy"` (Alert when keyword **does not exist** — catches both HTTP 503 and degraded payloads!)
   - **Monitoring Interval:** `5 minutes`
   - **HTTP Method:** `GET`
   - **Alert Contacts:** Your admin email
3. Create **Monitor 2 (Frontend Availability):**
   - **Monitor Type:** HTTP(s)
   - **Friendly Name:** `Matsya Web App`
   - **URL:** `https://matsya.app/login`
   - **Monitoring Interval:** `5 minutes`
   - **Alert Contacts:** Your admin email
4. *(Optional)* **Monitor 3 (Synthetic Login via API endpoint):**
   - **Monitor Type:** HTTP(s) with Custom HTTP Headers (or use the free GitHub Actions monitor in Section 3 below)
   - **URL:** `https://api.matsya.app/api/health/synthetic-check`
   - **HTTP Method:** `POST`
   - **Custom Header:** `X-Monitor-Secret: <your SYNTHETIC_MONITOR_SECRET from Render>`

### Option B — Better Stack Uptime (Free tier supports 3-minute monitors & built-in incident timelines)
1. Create a free account at `https://betterstack.com/uptime`.
2. Add **Monitor 1 (API Deep Health):**
   - **URL:** `https://api.matsya.app/health`
   - **Alert us when:** URL doesn't contain keyword `"healthy"` (or HTTP status is not `200`)
   - **Check frequency:** `3 minutes` or `5 minutes`
   - **Alert channel:** Email (`darshil@matsya.app`)
3. Add **Monitor 2 (Synthetic Login Check):**
   - **URL:** `https://api.matsya.app/api/health/synthetic-check`
   - **HTTP Method:** `POST`
   - **Request Header:** `X-Monitor-Secret: <your SYNTHETIC_MONITOR_SECRET>`
   - **Check frequency:** `5 minutes`
   - **Expected status:** `200` (returns `503` if test-account login fails)

---

## 3. 5-Minute Synthetic Login Check (External + In-Process)

1. **Create a dedicated verified test account** (ordinary `USER` role, strong random password, never an Admin/Officer account), e.g., `monitor@matsya.app`.
2. **In Render** (for in-process 5-minute checks and `POST /api/health/synthetic-check`):
   - `SYNTHETIC_LOGIN_EMAIL` = your dedicated test account email
   - `SYNTHETIC_LOGIN_PASSWORD` = strong password for that test account
   - `SYNTHETIC_LOGIN_ENABLED` = `true`
   - `SYNTHETIC_MONITOR_SECRET` = strong random secret (for Better Stack / UptimeRobot POST checks)
   - `ADMIN_NOTIFY_EMAIL` = `darshil@matsya.app`
   - Routine login / new-device email alerts are automatically suppressed for `SYNTHETIC_LOGIN_EMAIL` so your inbox stays clean and only receives failure/recovery alerts.
3. **In GitHub Repository Settings → Secrets and variables → Actions** (for the independent external monitor in `.github/workflows/synthetic-monitor.yml`, which still alerts you even if Render itself is completely unreachable):
   - Add Secrets: `SYNTHETIC_LOGIN_EMAIL`, `SYNTHETIC_LOGIN_PASSWORD`, `RESEND_API_KEY`, `ADMIN_NOTIFY_EMAIL`.
   - Trigger **Actions → Synthetic Login & Health Monitor → Run workflow** once to confirm it turns green.
