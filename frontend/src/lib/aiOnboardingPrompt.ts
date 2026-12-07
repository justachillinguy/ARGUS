export function buildFullAISetupPrompt(opts: {
  investigationId?: number | string
  target?: string
  targetType?: string
}) {
  const invRef = opts.investigationId ? String(opts.investigationId) : '<INVESTIGATION_ID>'
  const tgtRef = opts.target?.trim() || '<TARGET>'
  const ttypeRef = opts.targetType?.trim() || 'domain'

  return `You are operating ARGUS OSINT in FULL AI MODE (Agent Prompts · No Direct LLM HTTP Endpoint).

TARGET WORKSPACE
- Investigation ID: ${invRef}
- Primary Target: ${tgtRef} (${ttypeRef})

HOW TO CONNECT (Choose A or B)
A) MCP Server (Recommended for Claude Desktop / Cursor / Antigravity / MCP Agents):
   Start stdio MCP: argus mcp   (or: python argus_cli.py mcp)
   Call tools in this exact order so you never lose context:
   1. argus_list_investigations -> confirm investigation_id (${invRef})
   2. argus_set_ai_mode(investigation_id=${invRef}, ai_mode="ai_only")
   3. argus_get_investigation_context(investigation_id=${invRef}) -> inspect ALL entities, E# evidence IDs, contradictions, and app_matrix
   4. argus_build_task_prompts(investigation_id=${invRef}) -> compile task-specific prompts
   5. Read each task prompt and run missing collectors with argus_run_collector (e.g. social.deep_extract, dorks.osint_search, google.assetlinks, github.deep, apps.google_ecosystem)
   6. If images/location exist, run argus_run_image2location(investigation_id=${invRef}) and argus_palantir_fusion(investigation_id=${invRef})
   7. Submit structured JSON findings + proposed_actions via argus_submit_task_result(investigation_id=${invRef}, prompt_id=..., response_text=..., auto_apply=true)

B) CLI Loop (Terminal Agents):
   - argus ai mode ${invRef} ai_only
   - argus ai build-prompts ${invRef}
   - argus ai tasks ${invRef}
   - argus ai prompt ${invRef} <TASK_ID>
   - argus ai run-module ${invRef} <MODULE_ID>
   - argus ai image2loc ${invRef}
   - argus ai fusion ${invRef}
   - argus ai dorks "${tgtRef}"
   - argus ai submit ${invRef} <TASK_ID> --response "<SUMMARY_AND_JSON>" --auto-apply

STRICT GUARDRAILS (DO NOT GET LOST)
1. EVIDENCE-FIRST: Cite exact Evidence IDs (E1, E2...) or Record IDs (R1...) for every factual claim. Never invent data or guess missing fields.
2. SEPARATE HYPOTHESES FROM FACTS: Label unverified inferences clearly. Never assert an unverified geolocation guess or shared CDN IP as confirmed ownership.
3. HONEST BOUNDARIES: Never attempt to bypass logins, private accounts, CAPTCHAs, or non-public APIs. Record auth_gated / anti_bot_blocked / exif_stripped states explicitly.
4. AVOID INFINITE LOOPS: Check contradictions and existing runs before re-running the same module. Once tasks have clear evidence-cited answers, submit and stop cleanly.`
}

export const MCP_CLIENT_CONFIG_SNIPPET = `{
  "mcpServers": {
    "argus-osint": {
      "command": "argus",
      "args": ["mcp"]
    }
  }
}`
