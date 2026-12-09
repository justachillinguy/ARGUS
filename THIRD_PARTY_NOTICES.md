# Third-party software and notices

**Inventory snapshot:** 2026-12-07 UTC. This is a maintenance inventory for the checked-in Python runtime lock (`backend/requirements.lock`) and the current frontend production dependency graph (`frontend/package-lock.json`). Versions and license identifiers below were extracted from package metadata and are not legal advice or a complete license-text compliance opinion. Re-run the CI dependency/license audit whenever either lock changes. Preserve each upstream distribution's LICENSE/NOTICE texts in redistributed packages, containers, and source bundles as required by that component's terms; this file does not replace those texts.

ARGUS's own intended license is the root [`LICENSE`](LICENSE). It currently contains an explicit unconfirmed copyright-holder placeholder; ownership and authorization to license must be confirmed before any public release. A dependency's license does not become ARGUS's license.

## Separately deployed SearXNG — AGPL-3.0

The optional `searxng` service is a separately deployed upstream container, is **not included in or linked into ARGUS's application code**, and remains licensed by its upstream copyright holders under **GNU Affero General Public License v3.0 (AGPL-3.0)**. ARGUS communicates with the configured service over its HTTP API. This repository includes configuration/deployment references only. Do not present SearXNG source or its container as MIT-licensed ARGUS. If you distribute, modify, or operate a combined/modified SearXNG deployment, review the applicable AGPL source-offer, notice, and network-use obligations with qualified counsel and include upstream license/source notices as required. Upstream project and license: <https://github.com/searxng/searxng> and <https://www.gnu.org/licenses/agpl-3.0.html>.

## Python runtime dependencies

Package metadata from the hash-locked production requirements. License expressions are recorded as supplied by the installed distribution; they have not all been independently confirmed against upstream license files.

| Package | Locked version | Declared license | Upstream |
|---|---:|---|---|
| annotated-doc | 0.0.7 | MIT | https://github.com/fastapi/annotated-doc |
| annotated-types | 0.8.0 | MIT | https://github.com/annotated-types/annotated-types |
| anyio | 4.16.0 | MIT | https://github.com/agronholm/anyio |
| certifi | 2026.11.20 | MPL-2.0 | https://github.com/certifi/python-certifi |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| charset-normalizer | 3.5.3 | MIT | https://github.com/Ousret/charset_normalizer |
| click | 8.5.1 | BSD-3-Clause | https://github.com/pallets/click |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | https://github.com/pyca/cryptography |
| dnspython | 2.9.2 | ISC | https://github.com/rthalley/dnspython |
| fastapi | 0.165.2 | MIT | https://github.com/fastapi/fastapi |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| idna | 3.21 | BSD-3-Clause | https://github.com/kjd/idna |
| opentelemetry-api | 1.46.1 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python |
| phonenumbers | 9.0.45 | Apache-2.0 | https://github.com/daviddrysdale/python-phonenumbers |
| Pillow | 13.0.0 | MIT-CMU | https://github.com/python-pillow/Pillow |
| psycopg | 3.3.10 | LGPL-3.0-only | https://github.com/psycopg/psycopg |
| psycopg-binary | 3.3.10 | LGPL-3.0-only | https://github.com/psycopg/psycopg |
| pycparser | 3.12 | BSD-3-Clause | https://github.com/eliben/pycparser |
| pydantic | 2.14.4 | MIT | https://github.com/pydantic/pydantic |
| pydantic-core | 2.50.5 | MIT | https://github.com/pydantic/pydantic-core |
| pydantic-settings | 2.16.4 | MIT | https://github.com/pydantic/pydantic-settings |
| python-dotenv | 1.2.4 | BSD-3-Clause | https://github.com/theskumar/python-dotenv |
| python-multipart | 0.0.34 | Apache-2.0 | https://github.com/Kludex/python-multipart |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| SQLAlchemy | 2.1.10 | MIT | https://github.com/sqlalchemy/sqlalchemy |
| setuptools | 84.2.1 | MIT | https://github.com/pypa/setuptools |
| Starlette | 1.10.0 | BSD-3-Clause | https://github.com/Kludex/starlette |
| typing-extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| typing-inspection | 0.4.5 | MIT | https://github.com/pydantic/typing-inspection |
| urllib3 | 2.8.0 | MIT | https://github.com/urllib3/urllib3 |
| uvicorn | 0.56.0 | BSD-3-Clause | https://github.com/encode/uvicorn |

`psycopg`/`psycopg-binary` use LGPL-3.0-only, a copyleft license with distribution conditions that need counsel/compliance review for the intended distribution model. `setuptools` is explicitly pinned to a current version in the runtime lock because some Python 3.11 base environments include an older copy; the current CI lock scan covers the pinned dependency. PostgreSQL itself is an external server and retains its own PostgreSQL License. Python test tooling is in `backend/requirements-dev.lock` and is not part of the runtime image.

## Frontend production dependency graph

The production graph was collected from the npm lock using `license-checker --production`; it includes peer dependencies present in the resolved graph. The app package itself is private and is excluded from this third-party list.

| Package | Locked version | Declared license |
|---|---:|---|
| @tanstack/query-core | 5.108.6 | MIT |
| @tanstack/react-query | 5.108.6 | MIT |
| @types/d3-color | 3.1.3 | MIT |
| @types/d3-drag | 3.0.7 | MIT |
| @types/d3-interpolate | 3.0.4 | MIT |
| @types/d3-selection | 3.0.14 | MIT |
| @types/d3-transition | 3.0.9 | MIT |
| @types/d3-zoom | 3.0.9 | MIT |
| @types/prop-types | 15.7.15 | MIT |
| @types/react | 18.3.32 | MIT |
| @types/react-dom | 18.3.7 | MIT |
| @xyflow/react | 12.12.1 | MIT |
| @xyflow/system | 0.0.84 | MIT |
| classcat | 5.0.5 | MIT |
| clsx | 2.1.1 | MIT |
| cookie | 1.1.1 | MIT |
| csstype | 3.2.4 | MIT |
| d3-color | 3.1.1 | ISC |
| d3-dispatch | 3.0.2 | ISC |
| d3-drag | 3.0.1 | ISC |
| d3-ease | 3.0.2 | BSD-3-Clause |
| d3-interpolate | 3.0.2 | ISC |
| d3-selection | 3.0.1 | ISC |
| d3-timer | 3.0.2 | ISC |
| d3-transition | 3.0.2 | ISC |
| d3-zoom | 3.0.1 | ISC |
| js-tokens | 4.0.0 | MIT |
| loose-envify | 1.4.0 | MIT |
| leaflet | 1.9.4 | BSD-2-Clause |
| lucide-react | 0.468.0 | ISC |
| Natural Earth 110m countries GeoJSON (`frontend/src/data/worldCountries.json`, derived from `world-atlas`) | 2.0.2 | Public Domain / ISC |
| react | 18.3.1 | MIT |
| react-dom | 18.3.1 | MIT |
| react-router | 7.18.7 | MIT |
| react-router-dom | 7.18.7 | MIT |
| scheduler | 0.23.2 | MIT |
| set-cookie-parser | 2.7.3 | MIT |
| use-sync-external-store | 1.7.0 | MIT |
| zustand | 4.5.7 | MIT |
| zustand | 5.1.0 | MIT |

Frontend packages include multiple MIT/ISC/BSD-3-Clause components. Their exact license texts and copyright notices are distributed in npm package archives and must be preserved when bundling/re-distributing the frontend in a Docker image or archive. Run `npm ci` and `npm audit` before release; this list is a snapshot, not a guarantee that future lock updates have equivalent obligations.

## Other independently governed software/services

- PostgreSQL, Docker, Node.js, Python, the operating system/base images, optional AI provider APIs, and search providers remain separate components/services under their respective terms.
- `searxng/searxng:latest` is a floating external container reference today. Pinning and validating its image/source and preserving its current license/source notices are still release tasks.
- No third-party ARGUS source code is asserted to be copied into this repository. Provenance findings and caveats remain in `docs/FIRST_RELEASE_AUDIT.md`.

## Maintenance procedure

1. Review each direct and transitive dependency, distribution license, bundled native component, and upstream NOTICE on every lockfile update.
2. Rebuild the actual source/container archives and inspect all included license files; a manifest-only scanner is insufficient.
3. Confirm the intended LGPL treatment for psycopg, the separate SearXNG AGPL deployment obligations, rights-holder identity, and source/distribution posture with qualified legal review.
4. Refresh versions and this inventory, rerun CI/SCA, and never infer that a clean vulnerability scan implies legal compatibility.
