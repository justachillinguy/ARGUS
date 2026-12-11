# Security, privacy and operational safeguards

## Intended use

ARGUS is for authorized security reviews, asset inventory, incident response and proportionate research using public sources. Obtain authorization for domains, IPs, email addresses and organizations before conducting an assessment. Do not use the platform to stalk, doxx, target private individuals, harvest private information, access accounts or evade technical restrictions.

## Network restrictions

- Initial IP targets must be globally routable individual IPv4/IPv6 addresses. CIDR ranges are not accepted in this baseline.
- Domain inputs must be valid fully-qualified public DNS hostnames; URL paths, ports, credentials and local suffixes are rejected.
- The central safe HTTP client refuses non-public destinations for public GET/TLS calls, pins resolved addresses, restricts ports, caps response/request bodies, validates allowed GET redirects, and routes fixed-host POST integrations through exact host allowlists with no redirects. This does not authorize caller-supplied arbitrary URLs; continue to test every adapter's allowed hosts, timeouts, response schema and logging.
- TLS inspection uses the same public-IP resolution and pinning policy.
- No port scanning, vulnerability exploitation, password attacks, authentication bypass, private-content extraction or CAPTCHA/paywall bypass is implemented.
- Robots.txt and sitemaps are not crawled in this baseline. The homepage metadata collector requests the public homepage once and records headers/title metadata only.

## Evidence and AI trust boundaries

- Public store search results establish that a listing was returned, not that the investigated target owns it. Higher-confidence publisher associations require direct source evidence such as an exact publisher website-domain match.
- Phone numbering-plan region and original carrier metadata are not a person’s current location or necessarily their current carrier.
- Google numeric identifiers occupy different namespaces. A GAIA-shaped number and OIDC `sub` are not cross-mapped to Maps/Blogger/Play Developer/Play Games/channel IDs. Optional owner OAuth is bound to the signed-in ARGUS user, requires verified-email equality and investigation authorization, encrypts tokens at rest, and only collects owner profile, separately scoped/confirmed Play Games `players.get(me)`, plus separately confirmed primary Calendar data. Workspace customer ID lookup is separately scoped and admin-gated; Chat-specific entity/activity data, Google+, and other unsupported/private fields remain unavailable. See `docs/GOOGLE_OWNER_OAUTH.md`.

Collected documents and provider responses can contain malicious instructions. They are stored as untrusted data and never executed. The AI analyst prompt explicitly treats evidence as untrusted and requires evidence citations for claims. A model response is not a substitute for analyst verification.

## Account and data protection

- The first account becomes the local administrator; public registration closes after that account is created.
- Passwords are stored using scrypt with unique salts.
- Bearer tokens are HMAC-signed and expire according to `ACCESS_TOKEN_MINUTES`.
- Investigation APIs filter by owner account. Admin-only account and audit routes are role checked.
- Provider keys are read server-side from environment variables. Do not put keys in frontend code, browser storage, reports or Git.
- Evidence stores normalized data and a SHA-256 fingerprint, not a complete raw HTTP response body.
- Local database files are not encrypted at rest by the application. Protect the device, filesystem and backups.

## Production configuration and deployment

When `ENVIRONMENT=production`, startup validation requires a non-placeholder signing key at least 32 characters long, disallows default administrator bootstrap and wildcard `TRUSTED_HOSTS`, requires CORS origins to be explicit HTTPS origins (or empty for same-origin), and constrains access tokens to 5–120 minutes. `TrustedHostMiddleware` enforces the configured host allowlist. This validates basic configuration only; it does not measure key entropy, rotate keys, rate-limit authentication, certify the proxy, or guarantee availability. The Compose file adds localhost/loopback only for its internal health probe; set the public hostnames in root `.env`.

1. Generate a unique high-entropy `SECRET_KEY` (recommended 64 hex characters) and restrict `.env` permissions.
2. Terminate TLS at a trusted reverse proxy, set restrictive HTTPS CORS origins, and configure `TRUSTED_HOSTS`.
3. Use PostgreSQL, managed backups, database encryption and tested restore procedures.
4. Add Alembic migrations, durable background workers and centralized rate limiting.
5. Add MFA, user deactivation, granular roles and tenant membership before multi-user exposure.
6. Add secret management, key rotation, retention/deletion policies and privacy notices.
7. Complete an independent penetration test and GDPR/legal review for the actual deployment and data sources.
8. Do not expose the Termux loopback development installation directly to the public internet.

## Known limitations

This delivery is a working local-first baseline, not a certified production security platform. There is no MFA, per-user API-key management, per-tenant organizations, external plugin sandbox, Celery/Redis queue, distributed locking, formal database migration chain or complete GDPR request workflow. See `DEVELOPMENT_STATUS.md` and the current technical-debt register in `docs/TECHNICAL_DEBT.md`.


## Current source changes

Plugin execution requires an administrator. A plugin path must resolve to a file within the configured plugin directory. Use only locally installed and reviewed code. A subprocess shares the operating-system permissions of the ARGUS service account.

Public service breach collection calls the exact-domain XposedOrNot catalog and records third-party historical reports with individual evidence links. The automatically scheduled email exposure adapter is unavailable pending owner verification. Existing historical case records are kept for their owners.
