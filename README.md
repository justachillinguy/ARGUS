 <div align="center">

<img src="docs/assets/argus-hero.gif" alt="ARGUS — Cinematic Intelligence Reveal" width="100%">

<br>

# ARGUS

### EVERY SIGNAL HAS A STORY.

**Evidence First. Intelligence Connected.**

An intelligence workspace for discovering public information, investigating entities, connecting relationships and transforming fragmented evidence into meaningful, navigable intelligence.

<br>

[![License](https://img.shields.io/github/license/justachillinguy/ARGUS?style=for-the-badge&color=B91C1C)](LICENSE)
[![Stars](https://img.shields.io/github/stars/justachillinguy/ARGUS?style=for-the-badge&color=18181B)](https://github.com/justachillinguy/ARGUS/stargazers)
[![Issues](https://img.shields.io/github/issues/justachillinguy/ARGUS?style=for-the-badge&color=7F1D1D)](https://github.com/justachillinguy/ARGUS/issues)
[![Last Commit](https://img.shields.io/github/last-commit/justachillinguy/ARGUS?style=for-the-badge&color=991B1B)](https://github.com/justachillinguy/ARGUS/commits/main)

<br>

**[EXPLORE ARGUS](https://github.com/justachillinguy/ARGUS) · [DOCUMENTATION](docs/) · [INSTALLATION](docs/TERMUX.md) · [REPORT AN ISSUE](https://github.com/justachillinguy/ARGUS/issues)**

</div>

---

<div align="center">

### THE INVESTIGATION BEGINS WITH A SINGLE SIGNAL.

*One username. One domain. One post. One piece of evidence.*

**ARGUS brings the pieces together.**

</div>

---

# 01 — THE PLATFORM

ARGUS is an open-source intelligence investigation platform designed to bring public-source research, evidence management, entity correlation and interactive intelligence visualization into one unified workspace.

Instead of treating information as disconnected search results, ARGUS organizes discoveries into structured investigations.

Every finding can contribute to a broader picture.

Every relationship can be inspected.

Every conclusion can be traced back to its supporting evidence.

## WHAT YOU CAN DO

<table>
<tr>
<td width="50%" valign="top">

### ◈ INVESTIGATE

Create structured investigations, manage targets, execute compatible intelligence collectors and organize discoveries.

</td>
<td width="50%" valign="top">

### ◈ DISCOVER

Explore public information through search providers, platform-specific collectors and previously collected intelligence.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### ◈ CONNECT

Correlate entities, usernames, domains, applications, content and observations through explainable relationships.

</td>
<td width="50%" valign="top">

### ◈ EXPLORE

Navigate interactive intelligence graphs, relationship paths, connected components and investigation timelines.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### ◈ VERIFY

Inspect evidence provenance, source reliability, contradictions and confidence limitations.

</td>
<td width="50%" valign="top">

### ◈ REPORT

Generate structured investigation reports and export portable investigation data.

</td>
</tr>
</table>

---

# 02 — INSIDE ARGUS

<div align="center">

<img src="docs/assets/dashboard.png" width="100%" alt="ARGUS dashboard">

<sub>THE INVESTIGATION WORKSPACE</sub>

</div>

## INTELLIGENCE WORKSPACES

### 01. Investigation Management

A centralized workspace for organizing research.

- Multiple investigations.
- Target management.
- Collector execution.
- Investigation history.
- Evidence organization.
- Entity management.
- Analyst annotations.
- Investigation portability.

### 02. Universal Intelligence Collection

A modular collection ecosystem supporting multiple public-source intelligence categories.

- Username intelligence.
- Domain intelligence.
- DNS and RDAP.
- Certificate and infrastructure information.
- Email intelligence.
- Phone-number metadata.
- Public social information.
- Application and developer research.
- Repository intelligence.
- Other supported intelligence collectors.

Available operations depend on the target, configured providers and their actual capabilities.

### 03. Username Intelligence

Explore username variations and potential public profile references.

- Username normalization.
- Separator variations.
- Platform syntax validation.
- Candidate generation.
- Profile URL construction.
- Public-source lookup integrations where configured.
- Candidate comparison.
- Evidence-based analysis.

A similar username is a research lead, not proof of identity.

### 04. Social Intelligence

Organize supported public social information into navigable investigations.

- Public profiles.
- Posts and videos.
- Captions.
- Public comments.
- Replies where available.
- Mentions.
- Hashtags.
- Reposts.
- Public engagement metrics where exposed.
- External references.

Platform capabilities vary. Stories, highlights and engagement information depend on the availability and permissions of individual sources.

### 05. Search Fabric

Connect different search capabilities through one research workflow.

- Configured web search providers.
- GitHub repository discovery.
- Contextual search queries.
- Advanced search operators.
- Optional SearXNG integration.
- Search result normalization.
- Local investigation evidence search where configured.

### 06. Provider Scout

Discover and evaluate potential intelligence sources.

- GitHub project discovery.
- Public tool discovery.
- Source metadata.
- Capability evaluation.
- Documentation inspection.
- License and terms review.
- Candidate approval workflow.

Discovered tools are not automatically trusted or executed.

---

# 03 — SEE THE CONNECTIONS

<div align="center">

<img src="docs/assets/intelligence-graph.png" width="100%" alt="ARGUS intelligence graph">

<sub>FROM INDIVIDUAL OBSERVATIONS TO CONNECTED INTELLIGENCE</sub>

</div>

## THE INTELLIGENCE GRAPH

Information becomes more useful when its relationships are understandable.

ARGUS provides interactive graph exploration with:

- Multiple visualization modes.
- Constellation layouts.
- Hierarchical layouts.
- Radial layouts.
- Grid layouts.
- Relationship filtering.
- Entity filtering.
- Confidence filters.
- Verification filters.
- Relationship aggregation.
- Individual relationship inspection.
- Neighbor exploration.
- Shortest paths.
- Connected components.
- Graph analytics.
- Evidence inspection.

### UNDERSTAND COMPLEX RELATIONSHIPS

Switch between different levels of detail:

| Mode | Purpose |
|---|---|
| Clean Overview | Readable aggregated intelligence graph |
| Relationship Groups | Explore relationships by category |
| All Relationships | Inspect individual relationship records |
| Focus Mode | Investigate a selected entity and its neighborhood |

Aggregated relationships preserve access to their original records and supporting evidence.

The objective is simple: make complex investigations easier to understand without sacrificing information.

---

# 04 — EVIDENCE IS EVERYTHING

<div align="center">

<img src="docs/assets/evidence-workspace.png" width="100%" alt="ARGUS evidence workspace">

</div>

## EVIDENCE MANAGEMENT

ARGUS is built around evidence and provenance.

Important observations can retain:

- Source provider.
- Original URL.
- Collection timestamp.
- Publication timestamp when available.
- Observation type.
- Content hash.
- Verification status.
- Confidence limitations.
- Related entities.
- Relationship references.

## INTELLIGENCE CORRELATION

Connect relevant observations through:

- Entity resolution.
- Relationship discovery.
- Duplicate detection.
- Contradiction detection.
- Temporal analysis.
- Competing hypotheses.
- Analyst decisions.
- Evidence paths.

AI-generated interpretations remain distinguishable from original source observations.

A relationship should always have an explainable basis.

---

# 05 — FROM RESEARCH TO RESULTS

<div align="center">

<img src="docs/assets/investigation-timeline.png" width="100%" alt="ARGUS investigation timeline">

</div>

## THE INVESTIGATION WORKFLOW

```mermaid
flowchart TD
    A["Initial Target"] --> B["Investigation Setup"]
    B --> C["Select Compatible Modules"]
    C --> D["Public-Source Collection"]
    D --> E["Evidence Normalization"]
    E --> F["Entity Correlation"]
    F --> G["Intelligence Graph"]
    G --> H["Evidence Verification"]
    H --> I["Investigation Report"]

    style A fill:#450A0A,color:#fff,stroke:#DC2626
    style E fill:#18181B,color:#fff,stroke:#991B1B
    style G fill:#450A0A,color:#fff,stroke:#DC2626
    style I fill:#18181B,color:#fff,stroke:#DC2626
```

Every investigation is organized around a target, a collection plan, supporting observations and the relationships between them.

---

# 06 — INTELLIGENCE REPORTING

Turn investigation findings into structured deliverables.

Supported report and portability formats include:

- JSON.
- CSV.
- HTML.
- Markdown.
- PDF.

Investigation portability supports individual and bulk export/import workflows.

Portable investigation data should preserve its supported entities, evidence, relationships and associated investigation information without exposing account credentials or server secrets.

---

# 07 — HOW ARGUS IS BUILT

<div align="center">

**A MODULAR INTELLIGENCE ARCHITECTURE**

</div>

```mermaid
flowchart TB
    U["ARGUS Frontend"]
    API["FastAPI Backend"]
    AUTH["Authentication & Authorization"]
    COL["Collector Ecosystem"]
    SEARCH["Search Fabric"]
    DB["SQLAlchemy / Database"]
    EVIDENCE["Evidence Engine"]
    CORRELATION["Entity Resolution"]
    GRAPH["Graph Intelligence"]
    AI["AI-Assisted Analysis"]
    REPORT["Reporting & Export"]

    U <--> API
    API --> AUTH
    API --> COL
    API --> SEARCH
    API <--> DB
    COL --> EVIDENCE
    SEARCH --> EVIDENCE
    EVIDENCE --> CORRELATION
    CORRELATION --> GRAPH
    CORRELATION --> AI
    GRAPH --> REPORT
    AI --> REPORT
```

## TECHNOLOGY

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| UI | Tailwind CSS and reusable components |
| Visualization | React Flow / @xyflow/react |
| Backend | Python, FastAPI |
| Data access | SQLAlchemy |
| Local database | SQLite |
| Hosted database | PostgreSQL |
| Search | Search Fabric and optional SearXNG |
| Testing | Pytest and frontend testing tools |

## DESIGN PRINCIPLES

**Modularity**

Collectors and external providers operate through organized interfaces.

**Evidence provenance**

Important findings retain their originating source.

**Explainable correlation**

Relationships should be inspectable rather than unexplained assertions.

**Local-first operation**

The application supports local operation without requiring every optional external service.

**Extensibility**

New approved collectors, integrations and intelligence sources can be added without redesigning the entire platform.

---

# 08 — GETTING STARTED

ARGUS supports different installation and deployment configurations.

Choose the environment that suits your needs.

| Environment | Guide |
|---|---|
| Windows | [Installation documentation](docs/) |
| Linux / macOS | [Installation documentation](docs/) |
| Docker | [Deployment documentation](docs/) |
| Android Termux | [Termux guide](docs/TERMUX.md) |
| Vercel frontend | [Vercel guide](docs/VERCEL.md) |

### Requirements

Depending on the chosen installation method:

- Python.
- Node.js.
- Git.
- SQLite or PostgreSQL.
- Optional Docker.
- Optional external provider credentials.

Not every external integration requires an API key.

Consult the configuration documentation for actual provider requirements.

### Local installation

Follow the repository installation guide for the correct environment-specific commands.

```bash
git clone https://github.com/justachillinguy/ARGUS.git
cd ARGUS
```

Continue with the documented dependency installation, configuration and startup procedure for your system.

---

# 09 — BUILT FOR EXTENSIBILITY

ARGUS is designed around independent intelligence modules and external providers.

Contributors can improve existing collectors, introduce new public-source integrations, refine entity resolution, improve evidence processing and extend graph functionality.

Useful contribution areas include:

- New collectors.
- Search providers.
- Evidence normalization.
- Entity resolution.
- Graph analytics.
- Social intelligence.
- Import/export.
- UI/UX.
- Testing.
- Documentation.

See [CONTRIBUTING.md](CONTRIBUTING.md) for development guidelines.

---

# 10 — PRIVACY, SECURITY & RESPONSIBLE USE

ARGUS is intended for permitted public-source research and expressly authorized investigations.

External services have their own permissions, limitations, costs and usage policies.

The platform does not grant access to private accounts, private messages or restricted information.

Important safeguards include:

- Evidence provenance.
- Owner-level investigation access.
- Provider configuration boundaries.
- External-source attribution.
- Data validation.
- Investigation portability.
- Credential protection.

Read [SECURITY.md](SECURITY.md) before deploying ARGUS.

For vulnerabilities, use the repository's responsible disclosure process.

---

# 11 — THE PEOPLE AND ENGINEERING BEHIND ARGUS

ARGUS combines ideas from several areas of software engineering and intelligence research.

### WHY IT WAS BUILT THIS WAY

**Why React?**

To create an interactive investigation workspace capable of handling complex navigation, graphs and evidence exploration.

**Why FastAPI?**

To provide a modular backend with structured APIs and asynchronous integration capabilities.

**Why SQLAlchemy?**

To maintain consistent data models across local SQLite and hosted PostgreSQL configurations.

**Why an evidence-first architecture?**

Because intelligence should remain traceable to its original observations.

**Why graph intelligence?**

Because isolated findings reveal less than the relationships connecting them.

**Why modular collectors?**

Because information sources evolve, and integrations should be independently maintainable.

**Why local-first operation?**

Because investigators should retain control of their investigation data and their deployment environment.

---

# 12 — LICENSE

ARGUS is distributed under the MIT License, subject to the rights and copyright notices specified in the repository.

Third-party projects and dependencies retain their respective licenses.

See:

- [LICENSE](LICENSE)
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

---

<div align="center">

<br>

<img src="docs/assets/argus-footer.gif" width="100%" alt="ARGUS closing animation">

<br>

# ARGUS

### EVERY SIGNAL HAS A STORY.

**EVIDENCE FIRST. INTELLIGENCE CONNECTED.**

[Explore the repository](https://github.com/justachillinguy/ARGUS) · [View documentation](docs/) · [Report an issue](https://github.com/justachillinguy/ARGUS/issues)

<sub>Built with precision. Designed for discovery.</sub>

<br>

</div>
