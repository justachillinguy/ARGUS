# Email OSINT: supported checks, privacy, and credential safety

ARGUS has two different forms of email-related discovery; they must not be conflated:

1. **Direct email-source checks** (`email.platforms`) query a curated set of endpoints that accept an email address or publish an email-linked record. The current collector reports the actual per-provider result (public match, negative response, or inconclusive) and source metadata. Negative responses are not proof that no account exists.
2. **Username-handle pivots** (`username.platforms`) derive only a candidate from the email local-part and check public profile pages. A matching handle is a lead, not evidence that the profile belongs to that email owner. ARGUS reports this separately from direct email matches.
3. **Breach-exposure metadata** (`email.breaches`) can query Have I Been Pwned v3 when `HIBP_API_KEY` is configured, plus the supported public XposedOrNot and Hudson Rock metadata endpoints. Reports are limited to breach/provider names, dates, affected data classes, and remediation guidance.

The number of checks is the actual `checked_count` returned by the collectors for that version/configuration, not a marketing total. ARGUS does not claim to check 264 services unless that exact run includes 264 implemented endpoints. Inconclusive, blocked, rate-limited, or unavailable endpoints stay labeled as such.

## External requests and consent

Email-based collection sends the queried email or derived handle to the selected upstream providers as part of their lookup request. Review provider status/configuration and only run it for an address you own or are authorized to assess. For privacy, prefer provider-owned API access where available, follow provider terms/rate limits, and avoid repeating scans unnecessarily. ARGUS does not require or store an account password for these checks.

## Password and credential boundary

ARGUS intentionally does **not** retrieve, display, store, or export leaked cleartext passwords, partial password fragments, password hashes, cookies, or infostealer login inventories. HIBP breach-account responses contain breach metadata and data-class labels, not the target's password. Password-risk labels from a provider are risk classifications only; they are not password material. Infostealer summaries retain only limited exposure metadata and omit host paths, machine names, IPs, and login inventories.

If a breach reports a `Passwords` data class, treat that as an exposure warning: change the affected password directly at the provider, change reused passwords elsewhere, enable MFA/passkeys, and revoke active sessions. Do not paste reused or current passwords into ARGUS. If a user independently wants to check a password, use a reputable password-manager/security checker with a privacy-preserving k-anonymity design, and never retrieve passwords from breach dumps.

## Termux

From a clone that already has Termux Python and Node.js installed, run `cd ~/ARGUS && bash install.sh && argus`. This command does not run `pkg update` or `pkg upgrade`. The installer installs the application's Python/Node dependencies and builds the frontend; those application dependencies are still required for ARGUS to run.
