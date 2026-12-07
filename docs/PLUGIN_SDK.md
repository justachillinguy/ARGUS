# ARGUS plugin SDK — manifest contract

## Current execution policy

This version supports the safe foundation of the plugin system: a versioned manifest schema, a common collector interface, a built-in module registry and provider-configuration metadata. It intentionally does **not** load or execute arbitrary third-party Python/JavaScript code. A manifest is descriptive metadata, not permission to execute a plugin.

External executable plugins require a separate worker process/container, explicit permission grants, resource/time limits, signed packages, dependency review, outbound network policy and administrator approval. Until that sandbox exists, third-party manifests must be reviewed and integrations must be implemented as built-in adapters.

## Manifest example

```json
{
  "schema_version": "1.0",
  "id": "example.passive-domain-source",
  "name": "Example Passive Domain Source",
  "version": "1.0.0",
  "author": "Your Organization",
  "description": "Reads passive domain observations from an approved API.",
  "supported_entities": ["domain"],
  "required_api_keys": ["EXAMPLE_PROVIDER_API_KEY"],
  "permissions": ["network:provider.example:443", "evidence:write"],
  "execution": {
    "mode": "isolated-worker",
    "timeout_seconds": 20,
    "max_response_bytes": 500000
  },
  "result_schema": "argus-evidence-v1"
}
```

## Collector contract

A built-in collector subclasses `app.collectors.base.Collector` and implements `collect(target) -> CollectionResult`. The result contains normalized entities, relationships with human-readable explanations and evidence records with a source URL, source name, timestamp at persistence, verification status and confidence. Collectors must be deterministic about target validation, bounded in response size, rate limited, fault isolated and explicit when a source is unavailable.

## Permissions vocabulary

- `network:<host>:443`: outbound HTTPS access only to the named provider host.
- `evidence:write`: permission to return evidence records to ARGUS.
- `entity:write:<type>`: permission to propose a specific entity type.
- `secrets:read:<name>`: explicit access to one named provider secret, never all environment variables.

Do not request broad filesystem, shell, browser-session, credential-store or unrestricted network permissions.
