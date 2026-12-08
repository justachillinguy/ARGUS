# Provider Scout: scope and source review

Updated 2026-12-07. This is a bounded source-discovery workflow, not a provider marketplace or an autonomous integration builder.

## Shipped behavior

- Authenticated analysts may search GitHub's documented repository search API and, when configured, Brave Search API. The user explicitly chooses each service and confirms before the exact entered phrase is transmitted. Do not submit case targets, personal data, or confidential information: the search providers receive the phrase and apply their own terms, rate limits, retention, and (for Brave) usage charges.
- GitHub search is public and unauthenticated; rate-limited availability is not guaranteed. Web search needs `BRAVE_SEARCH_API_KEY` in the backend environment. The credential is never returned to the client.
- Results are persisted per ARGUS user. The scout stores search-result metadata only, accepts HTTPS result links only, bounds response sizes, and does not fetch candidate pages, clone repositories, install plugins, or execute code.
- GitHub's 0–50 metadata signal score uses declared license identifier (10), stars (10 or 20), update recency (10 or 20), and an archived penalty (25). It measures only those metadata signals—not safety, project quality, legal compliance, license compatibility, maintainer integrity, or provider availability. Web results do not receive a score.
- `reviewed` and `rejected` are analyst annotations. Neither state approves runtime execution. No runtime approval/execution route currently exists.

## Candidate research and platform capability boundaries

Research findings below are leads only. None of these tools or services is integrated, approved, or represented as live-validated by ARGUS.

- TikTok's official Research API is eligibility/application gated and is not a general-purpose commercial feed: <https://developers.tiktok.com/docs/en/research-api-faq>. The official Display API is user-authorized profile/video functionality: <https://developers.tiktok.com/docs/en/display-api-overview>. Do not imply arbitrary-account Story collection is an official supported operation.
- Meta's official Instagram Stories endpoint is tied to permissions and tokens for Instagram professional-account access; its reference documents a 24-hour availability window and other limitations: <https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/stories>. This is not arbitrary public-account story scraping.
- `tamnd/tiktok-cli` (Apache-2.0 per repository metadata) describes a public-data CLI/MCP but depends in part on signed TikTok web API calls and documents WAF/network limitations. Its endpoint, terms, security, and dependency posture require review before any use: <https://github.com/tamnd/tiktok-cli>.
- `HasData/tiktok-mcp` advertises a hosted, API-key/credit-based service; its privacy/data handling, service terms, costs, and target disclosure require separate approval: <https://github.com/HasData/tiktok-mcp>.
- Instaloader is an established MIT-licensed Instagram downloader but documents login-based/private-profile and Story-related functionality. Its maturity/license does not make those operations appropriate or turn it into an arbitrary public Story API: <https://github.com/instaloader/instaloader>.
- PvGram's published terms prohibit automated tools, scripts, and scrapers; its marketing claims are not an integration surface: <https://pvgram.com/terms-of-service>. Do not automate consumer viewer sites.

Any future adapter proposal needs a code/security/license/terms/privacy review, exact documented operations and auth boundaries, transparent data handling and costs, and tests. Public comments, Stories, owner-authorized insights, and aggregate visible metrics must remain distinct. Missing fields are unknown, not zero. No social-data candidate has passed these gates in this slice.
