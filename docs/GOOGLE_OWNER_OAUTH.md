# Google owner-authorized OAuth integration

ARGUS supports an optional, owner-consented Google connection for the signed-in ARGUS user's own Google account. It is not a private-account lookup for an arbitrary investigation target. The OAuth account's verified email must match both the ARGUS session email and the investigation's email target; the investigation must also have `authorization_confirmed` set. The connection is per ARGUS owner and is not shared with other users.

## Server configuration

Set these variables in the backend environment (never in the frontend):

- `GOOGLE_OAUTH_CLIENT_ID`
- `GOOGLE_OAUTH_CLIENT_SECRET`
- `GOOGLE_OAUTH_REDIRECT_URI` — must exactly match a redirect URI registered on a Google OAuth Web client.
- `GOOGLE_OAUTH_TOKEN_ENCRYPTION_KEY` — generate a Fernet key with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`; keep it stable, private, and backed up securely. Existing stored tokens cannot be decrypted after key loss/change, so users must reconnect.

Enable Google Calendar API and/or Google Play Games Services API in the associated Google Cloud project for the features you intend to use. Configure the OAuth consent screen and any required verification / test users. The OIDC scopes `openid email profile` are baseline. Calendar read-only (`https://www.googleapis.com/auth/calendar.readonly`), Play Games (`https://www.googleapis.com/auth/games`), and Workspace Admin customer-read (`https://www.googleapis.com/auth/admin.directory.customer.readonly`) scopes are requested only when selected in the workspace UI before connect/reconnect. The Admin SDK scope requires an actual Workspace administrator; enable Admin SDK API and expect Google consent-screen verification/testing restrictions for sensitive scopes.

For a local backend, the example callback is `http://localhost:8000/api/v1/google/oauth/callback`. For deployment, set the public backend callback URL and register exactly that URI. Do not expose the OAuth client secret or Fernet key to the frontend, logs, or source control.

## User flow

1. Sign in to ARGUS with the same email as the Google account you own/are authorized to administer.
2. Create an email investigation with authorization confirmed for that account.
3. In its Google owner-authorized data panel, connect Google and review the requested scopes on Google's consent screen.
4. Select the owner authorization checkbox to collect the profile. Calendar events are a separate, unchecked-by-default choice; selecting it reads only the connected owner's primary calendar and returns at most 100 events per request.
5. Disconnect from the same panel to request Google token revocation and delete local token records. If Google is unreachable, local credentials are still deleted.

OAuth state is random, hashed at rest, one-use and short-lived; PKCE is used. Access and refresh tokens and pending PKCE verifiers are encrypted in the database. Google API calls use the pinned-IP safe HTTP client and redirects are not followed. A data export/report includes persisted owner-authorized evidence, so use the existing redaction controls and protect exported files. The collection route does not automatically refresh the AI summary, preventing this personal data from being sent to a configured external LLM without a separate analyst action.

## Supported fields and boundaries

- OIDC returns a Google `sub`, verified email, display name and profile photo URL. ARGUS keeps OIDC `sub` distinct from GAIA and does not infer that a profile photo is custom rather than default.
- The OIDC response does **not** expose cover photos, profile-photo custom/default state, last profile edit time, or account user-type classifications.
- Primary Calendar events are available only after explicit per-request consent and a Calendar grant. This is private owner data, not public-calendar discovery. Other calendars are not queried.
- With a separate Games-scope grant and per-collection checkbox, ARGUS calls the documented Play Games Services `players.get(me)` API. It can return the connected owner's Play Games player ID, display name, avatar and banner URLs, profile visibility, title, and API-returned experience-level fields. Player ID remains separate from GAIA and OIDC `sub`; only the owner `me` alias is called. The display name is not guaranteed to be a unique username. No target-supplied player IDs/emails/GAIAs are sent to Play Games.
- This API does not return global played-games history, a list of every game the owner played, or achievements across unrelated developers. GHunt's `v1whitelisted` endpoints and Android `games.firstparty` token-minting flow are private/undocumented and are deliberately not copied or called; only the documented Google Play Games Services API is used.
- An optional Admin SDK `customers.get(my_customer)` lookup returns Workspace customer ID/domain/creation time for a consenting Workspace administrator. This provides a Workspace customer ID, **not** a Chat-specific entity type; Chat users, memberships, messages and activity are not queried. Non-admin accounts receive an unavailable/permission warning.
- Google+ is discontinued; its former service/account fields are unavailable.
- Play Games player IDs are not GAIA or OIDC subject IDs. No Play Games API is called by this integration.
- Maps review statistics are not retrieved by numeric GAIA. ARGUS requires a directly verified public Maps contributor profile/reference for a separate public pivot; no such profile is inferred here.
- Existing investigation JSON and portability exports include the collected evidence; there is no separate Google-only export endpoint.

These statuses are included in the owner-collection evidence. Provider setup does not imply that every requested Google field exists or is available through a supported API.
