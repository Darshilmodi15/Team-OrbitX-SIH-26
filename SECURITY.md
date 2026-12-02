# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability, exposed credential, or privacy issue in **Matsya**, please report it privately instead of opening a public GitHub issue:

- **Email:** [support@matsya.app](mailto:support@matsya.app)
- **Subject:** `[Security] Brief description`

Please include steps to reproduce and the affected endpoint or component. Do **not** include live user passwords, OTP codes, or third-party API keys in issue trackers or screenshots.

We aim to acknowledge reports within 48 hours and remediate confirmed issues promptly.

## Security Practices

- Passwords are salted and hashed with bcrypt; OTPs and password-reset tokens are stored as SHA-256 HMAC digests with short expiries and attempt limits.
- Production sessions are stored as revocable server-side `device_sessions` records paired with short-lived HS256 JWTs.
- Production secrets (`DATABASE_URL`, `JWT_SECRET_KEY`, `RESEND_API_KEY`, `GEMINI_API_KEY`, `SARVAM_API_KEY`) are supplied exclusively through environment variables and are never committed to Git.
- Public registration always assigns the lowest-privilege `USER` role; Admin (`/admin`) and Officer (`/officer`) portals enforce strict role-based access control and separate rate limits.
