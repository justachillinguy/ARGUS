# Configuration and secrets

- Native development settings are loaded from `backend/.env` when launching from `backend/`; the example is `backend/.env.example`.
- Compose reads root `.env`; its template is root `.env.example`.
- Keep all credentials, Fernet keys, session signing keys, database URLs with passwords, and provider keys out of the frontend and source control.
- `VITE_API_BASE` is public frontend configuration. It must not contain credentials.
- Production configuration validates a sufficiently long non-placeholder `SECRET_KEY`, explicit trusted hosts, HTTPS-only explicit CORS origins (or none), no default admin bootstrap, and access-token lifetimes from 5 to 120 minutes. These checks are not a complete security review and do not validate key entropy, backups, proxy headers, or service availability.
- A locally configured AI/search/provider integration does not prove provider connectivity; use explicit provider workflows and review their privacy, rate, cost, and terms implications.

## Provider settings

Check **Settings → Data sources** in ARGUS to see which sources are available to the backend. The backend operator supplies keys and endpoints in the environment. Consult [backend/.env.example](../backend/.env.example) for supported names.

- Search Fabric uses explicitly configured providers and asks before sending the planned query. A hosted backend receives workspace searches from the app. External public search sends the query onward to the selected provider.
- AI features are optional. A model endpoint receives the case context and question when you use an endpoint-backed analysis action. Use a provider appropriate for that data. Endpoint configuration is server-side.
- Google account collection requires the matching owner's verified OAuth session and a separate scope grant for each supported workflow. See [Google owner OAuth](GOOGLE_OWNER_OAUTH.md).
- ARGUS keeps optional API keys server-side. The client cannot change deployment secrets from Settings.
