# Contributing

Thanks for helping improve ARGUS. Contributions should preserve the project's evidence-first behavior, privacy boundaries, existing routes and documented limitations. Read [`README.md`](README.md), [`docs/SECURITY.md`](docs/SECURITY.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), and [`docs/FIRST_RELEASE_AUDIT.md`](docs/FIRST_RELEASE_AUDIT.md) before proposing broad changes.

## Development checks

- Python 3.11: create a virtual environment in `backend/`, install `requirements-dev.lock` with `pip install --require-hashes -r requirements-dev.lock`, then run `python -m compileall -q app tests` and `pytest -q` from `backend/`.
- Node.js `^20.19.0 || >=22.12.0`: run `npm ci`, `npm audit`, `npm test`, and `npm run build` from `frontend/`.
- For dependency updates, update the appropriate source requirements and lockfile together, review the full production/transitive license and security diffs, and refresh `THIRD_PARTY_NOTICES.md`.
- Do not commit `.env`, local databases, uploaded intelligence, access tokens, provider credentials, generated catalogs, or test artifacts.

## Change expectations

- Add regression tests for behavior/security fixes, including negative owner-bound authorization tests when an endpoint handles investigation data.
- Keep network collection passive and scope-authorized. Reuse the safe egress helpers; do not add caller-controlled outbound URLs or bypass controls.
- Treat collector output, external pages, imported documents, and model output as untrusted data. Avoid logging secrets, personal data, full prompts, or raw authorization tokens.
- Keep claims in UI/docs tied to implemented behavior. Do not describe the in-process task runner as distributed, SearXNG as MIT, or the project as production-certified.
- Accessibility changes should preserve keyboard access, clear focus, reduced-motion preference, text labels, and responsive behavior.

## Pull requests and security reports

Describe rationale, compatibility and data/schema impact, tests actually run, and any manual validation that remains. Do not include personal data or live targets in fixtures. For a suspected vulnerability, avoid public issue disclosure; use the repository host's private security-reporting channel if enabled. No security contact is asserted by this repository until maintainers publish one.
