# Matsya Production Deployment Checklist

Short, repeatable verification checklist to run after every production deploy or secret rotation on **Render** (`https://api.matsya.app`) and **Vercel** (`https://matsya.app`).

> **Security rule:** Never paste real passwords, API keys, tokens, or connection strings into this file or git. Store all secrets only in Render, Vercel, Resend, or GitHub Actions secret stores.

---

## 0. Vercel CI/CD (GitHub Actions)

Frontend deployments to Vercel are gated by [`.github/workflows/vercel-ci.yml`](../.github/workflows/vercel-ci.yml) using the repository root [`vercel.json`](../vercel.json):

- **CI Gate (`verify`):** Runs `npm ci`, `npm run lint` (`oxlint --deny-warnings`), `npm test` (Vitest), and `npm run build` (`tsc -b && vite build`) in `frontend/`.
- **Preview Deploys (`deploy-preview`):** Runs on same-repo pull requests to `main` touching `frontend/**`, `vercel.json`, or the workflow file; builds via `vercel pull` / `vercel build`, deploys with `vercel deploy --prebuilt`, and posts/updates a sticky preview URL comment on the PR.
- **Production Deploys (`deploy-production`):** Runs on pushes to `main` (or manual `workflow_dispatch` with `environment=production`) and promotes prebuilt artifacts with `vercel deploy --prebuilt --prod`.
- **No duplicate builds:** `"git": { "deploymentEnabled": false }` in root `vercel.json` disables un-gated native Vercel Git auto-deploys so every deploy passes CI first.

### One-Time GitHub Secrets Setup

Add these three secrets under **GitHub → Settings → Secrets and variables → Actions** before merging frontend changes to `main`:

| Secret | Where to find it |
| --- | --- |
| `VERCEL_TOKEN` | Vercel Dashboard → **Account Settings → Tokens → Create** (scope to the Matsya team/account) |
| `VERCEL_ORG_ID` | Run `npx vercel link` locally at the repo root and read `orgId` from `.vercel/project.json` (gitignored), or find **Team ID** in Vercel Team Settings |
| `VERCEL_PROJECT_ID` | Read `projectId` from `.vercel/project.json`, or find **Project ID** in Vercel Project Settings → General |

> Confirm **Root Directory** in Vercel Project Settings → General is set to repository root (`.` / empty) so Vercel uses the root `vercel.json`.

---

## 1. Change or Rotate a Secret (When Applicable)

- Update the target environment variable(s) in the host dashboard:
  - **Render (API):** `JWT_SECRET_KEY`, `DATABASE_URL` (use Neon's **pooled** `-pooler` URL), `RESEND_API_KEY`, `RESEND_WEBHOOK_SECRET`, `GOOGLE_CLIENT_ID`, `ADMIN_NOTIFY_EMAIL`, `FOUNDER_EMAIL_CRON_SECRET`, `SYNTHETIC_MONITOR_SECRET`.
  - **Vercel (Frontend):** `VITE_API_BASE_URL`, `VITE_GOOGLE_CLIENT_ID`.
- If rotating `JWT_SECRET_KEY`: expect existing signed-in users to sign in again; plan during low-traffic IST hours.
- If rotating `RESEND_API_KEY` or `RESEND_WEBHOOK_SECRET`: confirm the sending domain (`matsya.app`) and webhook (`https://api.matsya.app/api/webhooks/resend`) remain verified in Resend.
- Confirm `EMAIL_SANDBOX_MODE` is `false` (or unset) in production.

---

## 2. Redeploy & Verify Migrations + `/health`

1. Trigger redeploy on **Render** (and **Vercel** if frontend env vars or code changed).
2. Confirm in Render deploy logs that `alembic upgrade head` completes cleanly with a single head and no `StringDataRightTruncation` or connection errors.
3. Verify the deep health endpoint returns **HTTP `200`** with `"status": "healthy"`:
   ```sh
   curl -fsS https://api.matsya.app/health
   ```
   Confirm:
   - `checks.api.status == "ok"`
   - `checks.database.status == "ok"` (and `pooled: true` on Neon)
   - `checks.email.status == "ok"`
   - `login_available == true`

---

## 3. Log In With a Test Account (Password Flow)

1. Open `https://matsya.app/login` in a fresh private/incognito window.
2. Confirm the outage banner (`"Login is temporarily unavailable. We are fixing it."`) is **not** shown.
3. Sign in with your dedicated verified test account email + password.
4. Confirm:
   - You land on `/dashboard` cleanly without console errors or `503` responses.
   - Navigating to `/settings` shows your profile and active session.
   - Sign out (`Log out`) revokes the session cleanly.

---

## 4. Log In With Google

1. Open `https://matsya.app/login` in a fresh private/incognito window.
2. Click **Continue with Google** and complete sign-in with a test Google account.
3. Confirm:
   - `POST /api/auth/google` returns `200 OK` (no `401`/`503`/`ACCOUNT_STORAGE_UNAVAILABLE`).
   - You land on `/dashboard` (or `/location` for a first-time account) and reload keeps the session alive.

---

## 5. Confirm the OTP Email Arrives

1. Open `https://matsya.app/login` → switch to **Create account**.
2. Register with a disposable/test email address you control (e.g., an alias `+deploycheck` address).
3. Confirm:
   - The UI immediately advances to the 6-digit verification screen (email is queued asynchronously in `email_outbox`, never blocking the HTTP response).
   - Within ~30 seconds, the branded Matsya **Email Verification Code** arrives in the inbox from `noreply@matsya.app` (check spam if first test).
   - Entering the 6-digit code verifies the account and signs you in, followed by the Matsya welcome email.
4. *(Optional cleanup)* Delete the throwaway test account via **Settings → Delete account** and verify the account-deletion confirmation email arrives.

---

## 6. Post-Deploy Sanity Check

- Visit `/admin` with an Admin account and confirm:
  - **System Health** shows `HEALTHY`.
  - **Failed logins (24h)** is not spiking unexpectedly.
- Confirm external monitors (UptimeRobot / Better Stack + GitHub Actions synthetic check in [`docs/MONITORING.md`](./MONITORING.md)) remain green.
- If a past outage interrupted signups/OTPs, run the recovery helper (`backend/scripts/list_unverified_otps.py`) to identify affected users for outreach.
