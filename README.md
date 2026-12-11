<div align="center">

# ARGUS

**Every clue has a connection.**

![The ARGUS mechanical eye, with a rotating iris and crimson and amber light](assets/readme/hero-3d.gif)

**An open-source intelligence workstation for discovering, connecting, and understanding evidence.**

[Downloads](https://github.com/justachillinguy/ARGUS/releases) · [Install ARGUS](docs/INSTALLATION.md) · [Android setup](docs/ANDROID.md) · [Static artwork](assets/readme/hero-static.webp)

</div>

ARGUS gives you a workspace for researching public infrastructure, organizations, applications, and media. Start with a domain or another clue, review what the sources say, and trace the relationships that have evidence behind them. Run the engine on your own computer, connect to a trusted server, or use the Connected Android app with Termux.

## Start with one clue

Open **Home**, enter a domain such as `example.org`, and choose **Review target**. ARGUS suggests a target type for you to confirm. Pick a template if you want a starting point for the case and scope, or create a blank investigation. You can save the case and add notes before running any collection.

Then open **Evidence** to see how each observation was recorded, or open **Graph** to explore the connections. A graph edge can take you to the evidence behind it. The list view lets you examine relationships without using the canvas.

![ARGUS Home in Chromium with three example investigations](assets/readme/workspace.webp)

*The running application in Chromium with demo cases. The animated eye above is original branding artwork.*

[Watch a local media investigation](assets/readme/investigation-demo.gif) · [See the graph and list view](assets/readme/graph-demo.gif) · [View the mobile layout](assets/readme/mobile.webp)

## What you can do

- **Find information.** Review public DNS, registration, routing, certificate and application records using the sources available to your engine. Inspect the properties and hashes of media you are authorized to analyze.
- **Understand the evidence.** See source links, observation details, and verification state where supplied. Review observations, reported incidents and inferred links in context. A shared IP can show shared hosting. Ownership requires its own evidence.
- **Connect discoveries.** Filter a case graph, inspect individual relationships, or use the path tool. Move nodes to arrange your workspace and return to it later in the same browser profile. Timelines and maps help when relevant dates or geographic evidence exists.
- **Search saved cases and public sources.** Use **Search** for workspace records and saved queries. Use public search providers for external lookup, with a separate confirmation before sending a query.
- **Keep and share your work.** Add research notes, export reports, and move supported cases with a portable JSON bundle. Use a protected database and media backup for full recovery.
- **Use optional AI assistance.** Ask a configured model for explanations or a case summary. Review model interpretations against the cited evidence.

## Install ARGUS

### Windows

1. Download the Windows x64 setup from [GitHub Releases](https://github.com/justachillinguy/ARGUS/releases/tag/v0.2.0) and compare the file with the release checksum.
2. Run the installer and open **ARGUS**. The packaged app starts the local engine for you.

The linked setup is the published v0.2.0 build. Its signing status, source build steps and diagnostics are in the [Windows guide](docs/WINDOWS.md).

### Android

1. Install [Termux from an official source](https://github.com/termux/termux-app#installation).
2. Download the **Connected** APK from the [Android v0.2.10-rc.1 release](https://github.com/justachillinguy/ARGUS/releases/tag/v0.2.10-rc.1). Open ARGUS and follow the setup screen for the Termux command.
3. Run `argus start` in Termux, then return to ARGUS.

See the [Android guide](docs/ANDROID.md) for signing, connection recovery and the scope of the Standalone Preview.

### Linux

Use the [source installation guide](docs/INSTALLATION.md) with Python 3.11 and Node.js 22. Start the engine on loopback and open the address it shows. The guide also covers the optional Docker Compose setup and how to keep data across updates.

## How it works

The same React interface talks to a FastAPI engine. The engine saves cases and evidence in a database, manages collection tasks, and calls the providers you select. SQLite suits local use. A hosted setup needs a persistent backend, storage and an appropriate TLS configuration. ARGUS can use an optional AI endpoint, and case management works without a model.

Public sources can rate-limit access, change their response formats, or return incomplete data. Review the [capability comparison](docs/CAPABILITIES.md) for edition differences and the [audit](docs/NEXT_GENERATION_AUDIT.md) for what was exercised and what remains pending. Use ARGUS only with public or explicitly authorized data.

[Configuration](docs/CONFIGURATION.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) · [Architecture](docs/ARCHITECTURE.md) · [Security](docs/SECURITY.md) · [Changelog](CHANGELOG.md)

[MIT License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

---

## Support ARGUS

Bitcoin donations are optional and support ARGUS development. Send BTC on Bitcoin mainnet to the address below.

```text
bc1q4jmwl8s4ee388rn6jrku2lmjaawym98eqyrh7x
```
