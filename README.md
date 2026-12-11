<div align="center">

# ARGUS

**Every clue has a connection.**

![The ARGUS mechanical eye, lit in crimson and amber](https://raw.githubusercontent.com/justachillinguy/ARGUS/v0.2.13/assets/readme/hero-3d.gif)

**An open-source intelligence workstation that turns public clues into evidence you can inspect, connect, and share.**

[↓ Download for Windows](https://github.com/justachillinguy/ARGUS/releases/download/v0.2.13/ARGUS-Windows-x64-Setup.exe) · [↓ Download for Android](https://github.com/justachillinguy/ARGUS/releases/download/v0.2.13/ARGUS-Android-Connected-debug.apk) · [Start your first case](#start-with-one-clue) · [Donate BTC](#support-argus)

[Stable release v0.2.13](https://github.com/justachillinguy/ARGUS/releases/tag/v0.2.13) · [Static hero artwork](https://github.com/justachillinguy/ARGUS/blob/v0.2.13/assets/readme/hero-static.webp)

</div>

## Start with one clue

Got a domain name, an app listing, or a photo you’re allowed to examine? Give it a case. ARGUS keeps what you find, where it came from, and how it relates to the rest of your work in one place. That’s open-source intelligence (OSINT) in practice.

1. **Enter a clue.** Try `example.org` in **Home** and click **Review target**. ARGUS suggests a target type for you to confirm.
2. **Open a case.** Choose **Domain analysis** for a starting template, or create a blank case. You can add notes before collecting anything.
3. **Follow the evidence.** Open **Evidence** to see how a finding was recorded. Open **Graph** and select a connection to inspect what supports it.

![ARGUS Home showing the target review field and recent example cases](https://raw.githubusercontent.com/justachillinguy/ARGUS/v0.2.13/assets/readme/workspace.webp)

*The running application in Chromium with demo cases.*

<details>
<summary><strong>Watch a case and explore its graph</strong></summary>

The first clip shows a local media investigation. The second shows the graph and its list view.

![Recording of a local media investigation](https://raw.githubusercontent.com/justachillinguy/ARGUS/v0.2.13/assets/readme/investigation-demo.gif)

![Recording of the case graph and its accessible list view](https://raw.githubusercontent.com/justachillinguy/ARGUS/v0.2.13/assets/readme/graph-demo.gif)

</details>

## Follow the trail

| When you want to… | Open… |
| --- | --- |
| Check a domain, app listing, or media file | **Discover** or **Investigations** to review the sources available for that clue. |
| See why two findings might be related | **Graph** to inspect a connection and its evidence. |
| Work out what changed | **Timeline & Monitoring** to review dated observations. |
| Find something you already collected | **Search** to look through your saved work. |
| Hand off your research | **Reports** or **Portable export** to share a report or move a supported case. |

For a quick check, review the source link and any verification status shown. For a deeper investigation, record your scope, filter the graph, and compare conflicting observations. A shared IP can show shared hosting. Ownership takes separate evidence. Optional AI summaries can help you review a case, and the original evidence stays available for inspection.

## Install ARGUS

| Platform | Getting started |
| --- | --- |
| **Windows x64** | [Download the installer](https://github.com/justachillinguy/ARGUS/releases/download/v0.2.13/ARGUS-Windows-x64-Setup.exe), install it, and open **ARGUS**. It starts the local engine for you. The installer is unsigned. |
| **Android Connected** | Install [Termux from an official source](https://github.com/termux/termux-app#installation), then [download the APK](https://github.com/justachillinguy/ARGUS/releases/download/v0.2.13/ARGUS-Android-Connected-debug.apk). Follow the in-app setup, run `argus start` in Termux, and return to ARGUS. The APK is debug-signed. |
| **Linux** | Follow the [source installation guide](https://github.com/justachillinguy/ARGUS/blob/v0.2.13/docs/INSTALLATION.md#linux-source-setup) to run ARGUS locally and open it in your browser. |

[SHA-256 checksums](https://github.com/justachillinguy/ARGUS/releases/download/v0.2.13/SHA256SUMS.txt) · [Android setup and recovery](https://github.com/justachillinguy/ARGUS/blob/v0.2.13/docs/ANDROID.md) · [Mobile screenshot](https://github.com/justachillinguy/ARGUS/blob/v0.2.13/assets/readme/mobile.webp)

## Support ARGUS

Bitcoin donations are optional and support ongoing ARGUS development. Copy this address into your wallet and select the Bitcoin mainnet.

```text
bc1q4jmwl8s4ee388rn6jrku2lmjaawym98eqyrh7x
```

## Project guides

The local engine saves your work and calls the public or owner-authorized sources you choose. Source availability varies by platform and provider. Use the guides to see what your setup supports and how to keep your data backed up.

[Capabilities](https://github.com/justachillinguy/ARGUS/blob/v0.2.13/docs/CAPABILITIES.md) · [Configuration](https://github.com/justachillinguy/ARGUS/blob/v0.2.13/docs/CONFIGURATION.md) · [Troubleshooting](https://github.com/justachillinguy/ARGUS/blob/v0.2.13/docs/TROUBLESHOOTING.md) · [Architecture](https://github.com/justachillinguy/ARGUS/blob/v0.2.13/docs/ARCHITECTURE.md) · [Security](https://github.com/justachillinguy/ARGUS/blob/v0.2.13/docs/SECURITY.md) · [MIT License](LICENSE)
