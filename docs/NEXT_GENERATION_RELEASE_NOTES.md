# ARGUS v0.2.11-rc.1

This candidate introduces a redesigned workspace, a guided Connected Android setup, and more precise public service breach evidence. It is based on the v0.2.10-rc.1 source lineage.

- **Home and investigations.** Review a clue before collecting, start from a research template, copy or archive cases, and see recent discoveries and failures.
- **Graph and search.** Save node positions, undo or redo moves, open supporting evidence from individual edges, and restore search filters.
- **Android and Windows.** The app name is ARGUS on both platforms. Connected Android checks Termux setup and engine compatibility. Windows adds an X control that closes the native window and follows normal engine shutdown.
- **Evidence and safety.** Public breach reports are matched to exact service domains and have separate outcome and evidence records. Account-specific breach dispatch is disabled. Stream reconnects read persisted events in order and enabled plugins require an administrator to execute.

## Package scope

Use the per-file SHA-256 manifest and build information to verify any candidate download. A local debug signature verifies package integrity and usually uses a different key from a previously published APK. Verify the signer before attempting an in-place Android update. Keep a portable case export and a separate data backup before changing apps or engine builds.

The [platform comparison](CAPABILITIES.md) describes the selected runtime, including the limited Standalone Preview. The [audit](NEXT_GENERATION_AUDIT.md) and [development status](../DEVELOPMENT_STATUS.md) record test boundaries. No new stable build or deployment is claimed.
