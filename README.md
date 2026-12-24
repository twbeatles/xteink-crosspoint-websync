# XTEINK WebSync — Web & RSS to EPUB Wireless Sync for CrossPoint Reader

[![Release](https://img.shields.io/github/v/release/twbeatles/xteink-crosspoint-websync?color=blue&label=Release)](https://github.com/twbeatles/xteink-crosspoint-websync/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)]()
[![Firmware](https://img.shields.io/badge/Firmware-CrossPoint%20Reader-orange.svg)]()
[![Target](https://img.shields.io/badge/Devices-XTEINK%20X3%20%7C%20X4-brightgreen.svg)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[🇰🇷 한국어 안내 (Korean)](README.ko.md) · [📥 Download Latest Release](https://github.com/twbeatles/xteink-crosspoint-websync/releases/latest) · [📖 User Guide](docs/USER_GUIDE.md) · [🛠️ Developer Guide](docs/DEVELOPER.md)

[Development workflow and contribution guide](CONTRIBUTING.md) - Spec Kit is opt-in and is not used by default.

---

**XTEINK WebSync** is an all-in-one desktop companion designed for **XTEINK X3 and X4** e-ink readers running **CrossPoint firmware**. It transforms RSS/Atom feeds, tech blogs, web articles, newsletters, and YouTube captions into beautifully formatted, e-ink-optimized **EPUB** books, delivering them wirelessly over **Wi-Fi** without requiring a physical USB cable.

With built-in SQLite incremental tracking, it automatically eliminates duplicate articles so you only receive fresh content. It also seamlessly connects with your **Calibre** library or local ebook collection (EPUB, PDF, MOBI, TXT), letting you transfer books to your CrossPoint reader with a single click.

```mermaid
flowchart LR
    subgraph Sources["Diverse Content Sources"]
        RSS["RSS / Atom Feeds"]
        Blogs["Tech Blogs (Velog, Naver, Tistory, etc.)"]
        Web["General Web Articles (Smart CSS)"]
        YT["YouTube Captions"]
        Calibre["Calibre Library & Local Files"]
    end

    subgraph App["XTEINK WebSync Manager"]
        Scrape["Scraping & HTML Sanitization"]
        Builder["E-ink EPUB Builder\n(Themes / Daily Digest / Fonts)"]
        DB[("SQLite History DB\n(Per-device Delivery Tracking)")]
        Upload["CrossPoint Wi-Fi Sync Engine"]
        
        Scrape --> Builder
        Builder --> Upload
        Calibre --> Upload
        Upload <--> DB
    end

    subgraph Device["E-ink Device"]
        XTEINK["XTEINK X3 / X4\n(CrossPoint Reader)"]
    end

    Upload -->|"Wi-Fi (HTTP API)"| XTEINK
```

---

## 📌 Supported Devices & Environment

| Item | Details & Specifications |
| :--- | :--- |
| **Confirmed Devices** | **XTEINK X3**, **XTEINK X4** running CrossPoint firmware |
| **Other Hardware** | CrossPoint-compatible hardware exposing the `File Transfer` or `Calibre Wireless` HTTP API |
| **Connection** | Same local Wi-Fi network (`crosspoint.local` or reader's LAN IP address) |
| **Desktop App (Recommended)** | Portable standalone Windows executable (`.exe`, no installation required) |
| **Source Execution** | Python 3.10+ on Windows, macOS, or Linux |

> ⚠️ **Connection Note**: Ensure your XTEINK X3/X4 reader is powered on, connected to the same local Wi-Fi router as your PC, and set to **File Transfer** or **Calibre Wireless** mode before initiating sync or file management.

---

## 🚀 Quick Start

### Method 1: Windows Standalone Executable (Recommended for Most Users)

A zero-install, single portable executable for Windows users.

1. **Download**: Grab the latest `xteink-crosspoint-websync-v1.6.0.exe` (or newer) from [GitHub Releases](https://github.com/twbeatles/xteink-crosspoint-websync/releases/latest).
2. **Connect Device**: Launch the executable. In the **News Sync** tab, enter your reader's IP address (e.g., `192.168.0.25`) or `crosspoint.local` into the **X3 Address** field, then click **[Check Connection]**.
3. **Add Sites & Sync**: Click **[Add Site]** to pick from recommended presets (narrow by category: tech blogs, blogs & newsletters, life & design, global/English) or enter your favorite RSS feed URL. Then click **[Run Full Scraping & Sync to X3 Immediately]** at the bottom.

> 💡 **Info**: Configuration (`config.json`), history database (`sync_history.db`), generated books (`output/`), and logs (`logs/`) are automatically stored in the same folder as the executable.

### Method 2: Run from Python Source (Developers & Advanced Users)

Ideal for macOS/Linux users or those wanting to customize and contribute to the code.

```bash
# 1. Clone the repository
git clone https://github.com/twbeatles/xteink-crosspoint-websync.git
cd xteink-crosspoint-websync

# 2. Create and activate a virtual environment
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On macOS/Linux:
source .venv/bin/activate

# 3. Install core dependencies
pip install -r requirements.txt

# 4. (Optional) Install packages for cover generation, YouTube captions, translation & watchdog
pip install -r requirements-optional.txt

# 5. Start the GUI application
python x3_websync.py
```

### 💻 Useful CLI Commands

Run headless background sync tasks or verify system health from your terminal:

```bash
# Execute full scrape and wireless sync in headless mode (perfect for task schedulers)
python x3_websync.py --sync

# Check for updates from GitHub Releases
python x3_websync.py --check-update

# Display installed version information
python x3_websync.py --version

# Run core-module integrity and smoke check
python x3_websync.py --smoke
```

---

## ✨ Detailed Features

### 1. 13 Content Scrapers & Visual CSS Selector Assistant
Collect text from virtually any web source reliably:
- **Standard Feeds**: Full support for RSS 2.0 and Atom feeds.
- **Dedicated Platform Scrapers**:
  - `Velog` (Tech & developer blogs)
  - `Naver Blog` (Clean article scraping from mobile/desktop layouts)
  - `Tistory` (Korean publishing platform)
  - `Brunch` (Curated essays and articles)
  - `NEWNEEK` (Current events & trend newsletter)
  - `Soonsal` & `Uppity Moneyletter` (Finance and economy briefings)
  - `Substack` (Global newsletters)
  - `Naver Cafe` (Public community board posts)
  - `Naver Post` (service ended — the app reports this clearly)
  - `YouTube Captions` (Extracts Korean official/auto-generated transcripts from recent channel uploads)
- **Visual CSS Selector Assistant**:
  - Automatically inspects any arbitrary website's HTML DOM tree.
  - Detects existing RSS feeds and recommends the best scraper type.
  - Offers interactive point-and-click selection for article item containers, titles, links, and body content with live preview testing.

### 2. E-ink Optimized EPUB Builder
Engineered specifically for superior readability on monochrome electronic ink screens:
- **Tailored E-ink Themes**: Choose between `default`, `serif_classic`, `sans_modern`, and `dark_eink` typography themes.
- **Custom Styling**: Support for user custom CSS, custom fonts, adjustable font size, and line height settings — all EPUB options live in one **EPUB options** card on the News Sync tab.
- **Daily Compilation (Daily Digest)**: Choose between individual EPUB files per subscription or combine all newly scraped articles from the day into a unified **Daily Digest EPUB**.
- **Content Sanitization & Cover Generator**: Automatically strips distracting ads, social sharing widgets, tracking scripts, and invalid markup. Generates elegant, minimal cover images.

### 3. Smart Wireless Sync & Incremental Delivery
- **Wi-Fi Direct Upload**: Delivers EPUBs straight to the reader via CrossPoint's HTTP file management API.
- **Incremental Deduplication**: Tracks synced article URLs and hashes in an embedded SQLite database (`sync_history.db`). Only delivers genuinely new articles, conserving battery and storage.
- **Preview and Pick (Selective Sync)**: Review freshly fetched articles (with a body excerpt) before syncing, send only the stories you want, or **Build EPUB only** to check fonts/theme/cover without sending or recording history.
- **OPML Subscription Import and Export**: Review and select standard RSS/Atom feeds when moving subscriptions from another reader. Imported feeds start disabled.
- **Multi-Device Support**: Configure multiple XTEINK X3/X4 readers. In per-device history mode, each generated EPUB contains only the articles missing from its target device, preventing cross-device duplicate delivery.

### 4. Calibre Library Integration & Direct File Transfer
- **Calibre Database Integration**: Interacts directly with your PC's Calibre database (`calibredb`) to search, browse, and wirelessly send library books to your reader.
- **Direct Local File Upload**: Send existing `EPUB`, `PDF`, `MOBI`, and `TXT` files straight to the device without USB cables.
- **Calibre Watchdog Directory**: Detects newly saved or moved ebooks, waits for stable content, and retries failed delivery with durable per-device progress.

### 5. On-Device SD Card File Manager
Manage files on the XTEINK reader directly from your desktop when in `File Transfer` mode:
- **SD Card Browser**: Explore folders, inspect file sizes, and review stored books on the device.
- **File Operations**: Upload new files, download books back to PC, rename, move between directories, and delete files.
- **Old News Cleanup**: Scan for outdated daily news EPUBs in the Device Files tab and confirm which files to remove.

### 6. Automated Scheduler & Cloud Shared Data Folder
- **Scheduled Background Delivery**: Registers a daily run with Windows Task Scheduler, cron, or launchd. Keep the PC available and the reader in file-transfer mode at the scheduled time. WebSync does not configure Windows to wake the PC.
- **Recent Full Sync Result**: See the last outcome after reopening WebSync. On Windows, refresh the schedule card to check the operating system's task state and daily time.
- **Cloud Shared Data Folder (OneDrive / Google Drive / Dropbox)**:
  - Synchronize subscription configurations (`sites.json`) and delivery history (`synced_posts.json`) via a cloud storage directory.
  - Switch between desktop and laptop without receiving duplicate articles or losing feed settings. In per-device history, every PC's **primary reader** is treated as the same physical reader even when each PC stores a different address (e.g. a DHCP IP on one PC and `crosspoint.local` on another), so only new articles are sent. Additional readers are matched by the same configured address. Update every PC to v1.2.5+ and open the app once on each. Empty, truncated, malformed, or schema-invalid cloud files are rejected and never overwrite the shared copy.
  - When shared data import fails, article sync stops before delivery. A failed export is reported as a sync failure so you can retry after fixing the shared folder.

### 7. Advanced Services & Extensibility
- **Built-in OPDS Catalog Server**: Serves generated EPUBs as a standardized OPDS feed so you can browse and download books directly from OPDS-compatible reader apps.
- **Display language**: Follows the OS UI language (`auto`) or lock to Korean / English in **Advanced**. Restart the app after changing it.
- **Remote Web Dashboard**: Control sync operations, cancel tasks, and monitor automatically refreshed logs from any smartphone, tablet, or secondary PC on the same Wi-Fi network.
- **AI Summary & Translation**:
  - Summarize long articles into concise bullet points using OpenAI or local Ollama models.
  - Automatically translate foreign articles into your native language using LibreTranslate or googletrans.
- **Secure In-App Updates**: Check releases on GitHub with a single click. Validates releases using Ed25519 digital signatures and SHA-256 integrity hashes with automatic rollback protection.

---

## 🖥️ Application UI Overview

The desktop interface is organized into **5 dedicated tabs** with a persistent bottom control bar:

```
┌────────────────────────────────────────────────────────────────────────┐
│  [News Sync]   [Calibre Library]   [History]   [Device Files]   [Advanced]   │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  • News Sync       : Getting started, Sources, EPUB options, Device   │
│  • Calibre Library : Search PC Calibre books and upload wirelessly     │
│  • History         : View sent articles, delete entries to re-sync     │
│  • Device Files    : Browse XTEINK SD card, upload/download, cleanup   │
│  • Advanced        : App theme/language, OPDS, Dashboard, AI, Sharing │
│                                                                        │
├────────────────────────────────────────────────────────────────────────┤
│  [Sync now (collect → EPUB → send)]  [Preview and pick]  [Cancel]     │
│  Processing source 3/4…  [██████████████░░░░]   [Show log ▸]         │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 📂 File Storage & Privacy

All user data is stored locally in the application directory:

| Path | Purpose | Backup Recommended |
| :--- | :--- | :---: |
| `config.json` | Stores device addresses, subscribed feeds, schedules, and preferences | **Essential** |
| `sync_history.db` | SQLite database tracking delivered article URLs to prevent duplicates | **Recommended** |
| `output/` | Directory containing generated EPUB ebooks | Optional |
| `logs/` | Daily execution and error logs (`sync_YYYY-MM-DD.log`) | For diagnostics |
| `x3_websync_pipeline.lock` | Process lock file preventing concurrent GUI and CLI executions | Managed automatically |

> 🔒 **Privacy & Security**: Sensitive credentials such as AI API keys and dashboard auth tokens are masked (`****`) in the UI and stay in local configuration. Cloud Shared Data sync writes registered device host addresses and history identifiers to `synced_posts.json` so another PC can recognize the same reader. Keep the shared folder private. Local book and output paths are not exported.

---

## ❓ Frequently Asked Questions (FAQ)

### Q1. "Check Connection" fails to detect my reader.
- Ensure both your PC and XTEINK reader are connected to the **same Wi-Fi router / subnet**.
- Verify that your reader is currently in **File Transfer** or **Calibre Wireless** mode.
- If mDNS name resolution (`crosspoint.local`) is unsupported by your router, find the reader's numeric IP address (e.g., `192.168.0.50`) in your router or device Wi-Fi menu and enter it directly.

### Q2. Sync finishes, but reports "No new articles found".
- Check that your subscribed sites are checked as **Active**.
- Articles already sent in previous syncs are automatically filtered out. If you wish to re-deliver an article, open the **[History]** tab, delete the entry, and run sync again.

### Q3. YouTube caption scraping or cover generation fails in the Windows EXE.
- The standalone Windows EXE is optimized for lightweight execution and excludes heavy optional dependencies like `youtube-transcript-api` and `Pillow`. To enable these capabilities, run from Python source with `pip install -r requirements-optional.txt`.

### Q4. How do I automate sync every morning?
- In the **News Sync** tab under **Auto Schedule Settings**, select your desired daily delivery time (e.g., `07:00`) and click **[Register Schedule]**. The app will configure a native OS background task (Windows Task Scheduler) to automatically run `--sync` every morning.

---

## 📚 Documentation & Resources

- [📖 Detailed User Guide (docs/USER_GUIDE.md)](docs/USER_GUIDE.md) — Comprehensive walkthrough of each screen, selector assistant, and network configuration.
- [🛠️ Developer Guide (docs/DEVELOPER.md)](docs/DEVELOPER.md) — Architecture diagrams, module responsibilities, PyInstaller build steps, and test suites.
- [🔍 Project Audit Report (PROJECT_AUDIT.md)](PROJECT_AUDIT.md) — Deep-dive audit on code health, performance, and security.

---

## 📄 License
 
This project is licensed under the [MIT License](LICENSE) — see the [LICENSE](LICENSE) file for details.


## Reliability and offline reading

[Audit implementation and verification](docs/AUDIT_IMPLEMENTATION.md) records the fixes and test scope.

- Site image inclusion packages PNG/JPEG/GIF into EPUB for offline reading; Pillow remains optional for covers. Failed/unsupported/oversized images use alternate text.
- Closing the GUI cancels and drains accepted work before destroying the window. A new preview or selective sync starts with a fresh cancellation scope.
- The dashboard includes cancel and refreshes both status and logs every five seconds. An uncertain request result should be checked through status before submitting again.
- Cloud replicas reconcile per-installation snapshots in `.websync-replicas` alongside canonical JSON. Keep this directory in cloud sync. Only one PC should automatically deliver to the same reader; local cloud-folder locks do not provide cross-PC delivery exclusion.
- Delivery tracking skips acknowledged articles. A lost device response or a crash before the local history commit can still cause a retry; the current firmware API does not provide a durable delivery receipt.
- Transfer filenames preserve the original site name as set in the app (including Korean), replacing only filesystem-forbidden characters, plus an original-name hash; EPUB titles preserve their original language.

## Audit follow-up (2026-10-15)

Invalid imported site JSON is rejected as a whole before saving. Existing config and revision remain unchanged. On a startup configuration error, the GUI offers explicit recovery from a backup or chosen full configuration JSON; cancel leaves settings untouched. Close the app before CLI recovery:

```powershell
python x3_websync.py --recover-config "C:\path\to\known-good-config.json"
# Frozen app: .\x3_websync.exe --recover-config "C:\path\to\known-good-config.json"
```

Recovery validates first, preserves the rejected config as `config.json.rejected.<id>.json`, and keeps the existing `.bak`. It does not send books. `--sync` fails on invalid settings without opening a recovery dialog. A site export is not a full configuration backup; use the correct file to avoid replacing unrelated settings with defaults.

- Distinct feed URLs have separate source identities even when display names match. Full digests, preview, selection and EPUB-only builds retain both sources. Renaming preserves identity; changing the feed URL changes it. An ambiguous old selection containing only a shared name must be previewed again.
- Watch retries without another filesystem event, with exponential delays from 2 seconds up to 300 seconds. `calibre_watch.pending_jobs` retains content fingerprints and acknowledged targets; legacy `pending_files` is still recovered. Retry skips saved successes for unchanged content and target folder. Changed content is treated as new; a new target/folder needs delivery. Stop interrupts backoff and retains unfinished work, while an active HTTP request may finish within its timeout. Missing library files remain pending.
- Existing ASCII basenames keep their transfer naming behavior. Non-ASCII names hash the original basename and keep their original characters. New remote filenames can coexist with earlier names; there is no automatic remote migration or deletion. Batch checks reject equal resulting names before upload; finite hashes do not promise global collision freedom. Generated EPUB names also carry an 8-character hash of the article set, so a book built the same day on another PC or output folder does not replace an earlier book at the same device path.
- The lightweight EXE excludes Watch, googletrans, YouTube transcripts and Pillow. Use a source environment with the optional requirements for those features.

See the [completion matrix and verification evidence](docs/AUDIT_IMPLEMENTATION.md#2026-10-15-후속-구현) and [external validation runbooks / server design](docs/AUDIT_VALIDATION.md). Cross-PC exactly-once delivery remains a design item requiring device support.
