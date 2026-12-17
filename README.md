# RailOps Intelligence

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

![Version](https://img.shields.io/badge/version-1.0.7-087e72)
![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-3776AB)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688)
![Database](https://img.shields.io/badge/database-SQLite-003B57)
![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS-555555)
![Status](https://img.shields.io/badge/status-Development%20preview-orange)

**A railway-focused operational intelligence and workforce analytics platform**

`Python` · `FastAPI` · `JavaScript` · `SQLite` · `Playwright`  
**v1.0.7 - Production pilot assurance**

## Overview

RailOps Intelligence brings workforce reporting, operational change management, staffing reconciliation, safety follow-up and executive reporting into one browser-based workspace. It is designed to reduce the fragmentation of operational records held in messages, spreadsheets and manual reporting processes.

The platform combines structured data entry, CSV import and optional authorised message collection with deterministic analytical rules, effective-dated staffing requirements, controlled access and auditable operational records. Its desktop launcher manages the local application lifecycle; the application itself runs as a web service on the user's computer.

Version 1.0.7 builds on v1.0.6 staffing reconciliation and v1.0.5 collector compatibility, v1.0.4 dashboard persistence and group rotation, v1.0.3 executive reporting and theme management, the v1.0.2 railway-themed login and the v1.0.1 coordinated launcher and collector foundation. It is a development preview, not a production-certified or cloud-hosted SaaS release.

## What's new in v1.0.7

- Verify local SQLite snapshots and provide offline restore with session revocation.
- Add reporting coverage and internal reconciliation checks to System Health.
- Regenerate invalidated reports using their original scope.
- Add bounded process recovery and local diagnostic logs.
- Retain verified group-only collection and explicit shortage recognition.

See [Pilot operations](docs/PILOT_OPERATIONS.md) for recovery procedures and limits.

## v1.0.6 - Staffing exception reconciliation and shortage recognition

- Recognise explicit numerical staffing-shortage totals, including explicit zero, without inferring no-shows.
- Separate attendance and standalone shortage submissions; select one source per type.
- Add a period-wide review queue, source conflict indicators and stale-selection checks.
- Extend executive reports and CSV exports with shortage provenance and review status.
- Add nullable reconciliation columns without deleting existing data.

Retained collector improvements from v1.0.5:

- Expand Groups-control and selected-state recognition across alternate WhatsApp Web layouts.
- When the filter cannot be confirmed, require explicit group identity in the chat row (group identifier or group avatar marker), exact configured title and a matching conversation header.
- Expand bounded chat-list discovery and report exact eligible match counts and verification failures.
- Centralise release metadata and backfill missing release entries without changing existing ones; database registration dates are not original release dates.

Retained from previous releases:

- Persist valid dashboard date ranges, group selection and last permitted page per browser and web account.
- Improve automatic selection of imported service dates, including historical imports, while retaining manual date preferences.
- Use shared local collector startup settings (browser mode, date order, pairing and session path) in the desktop launchers.
- Rotate one configured group per scan cycle; use a verified Groups filter or explicit group-row identity and exact title/header checks. Skip unverifiable rows rather than use global chat search.
- Retain the following v1.0.3 capabilities:

- Detailed PDF and offline HTML executive reports, with scorecards, workforce, staffing and safety charts, group comparisons and data-quality notes.
- CSV exception register retained; report filenames use the RailOps product name.
- Independent default/rail palette and light/dark appearance settings, with saved browser preferences.
- Updated pie charts, KPI sparklines and daily trend charts; dashed segments distinguish missing dates from recorded values.
- Retains the neutral railway-themed login and coordinated collector lifecycle from previous releases.
- Version-aligned API, diagnostics, additive release history and isolated, checksum-verified Windows/macOS preview packages. No automatic migration from v1.0.0, v1.0.1, v1.0.2, v1.0.3, v1.0.4 or v1.0.5.

## Contents

- [Release at a glance](#release-at-a-glance)
- [Core modules](#core-modules)
- [Operational analytics and reconciliation](#operational-analytics-and-reconciliation)
- [System architecture](#system-architecture)
- [Technology stack](#technology-stack)
- [Installation and quick start](#installation-and-quick-start)
- [Data collection and configuration](#data-collection-and-configuration)
- [Security and data governance](#security-and-data-governance)
- [Repository structure](#repository-structure)
- [Validation and reproducibility](#validation-and-reproducibility)
- [Development history and roadmap](#development-history-and-roadmap)
- [Responsible use and limitations](#responsible-use-and-limitations)
- [Citation and licence](#citation-and-licence)

## Release at a glance

| Dimension | v1.0.7 scope |
| --- | --- |
| Workspace modules | 11 exposed application modules |
| Staffing categories | T002/T003, PWT, SPL and PL |
| Core input methods | Manual entry, CSV import, optional paired WhatsApp collector |
| Operational change categories | Before 15:00 and after 15:00 |
| Web roles | Administrator, manager, operator, viewer |
| Safety alert severity | Low, medium, high, critical |
| Report formats | Executive PDF, offline HTML, CSV exception register |
| Default database | Dedicated local SQLite workspace |
| Application endpoint | `http://127.0.0.1:8011` |
| Distribution | Windows setup and macOS application bundle |
| Release maturity | Development preview; native installation and live integration validation outstanding |

These are source-code capabilities, not measured performance improvements, commercial adoption or real operational results.

## Core modules

| Module | Purpose |
| --- | --- |
| Overview | Consolidated operational indicators and date/group filters. |
| Workforce | Attendance, workforce composition and staffing allocations. |
| Executive | Change-management trends, reported no-shows and staffing shortages. |
| Exceptions | Record change counts, review staffing gaps and select independent authoritative attendance and shortage submissions. |
| Safety & Alerts | Monitor reported near misses and late arrivals; record follow-up actions, severity, owner and status. |
| Reports | Generate, list and download executive PDF, offline HTML and CSV exception reports. |
| WhatsApp Monitor | Pair and manage the optional collector; review connection status and diagnostics. |
| Access Centre | Manage web users, roles, permissions, credential resets and account status. |
| Integration Centre | Review integration administration and available connection information. |
| System Health | Review application and system diagnostic information. |
| Settings | Configure operational groups, exact chat titles and effective-dated staffing plans. |

Access is governed by roles and permissions. The source includes inherited modules outside the exposed railway edition; HR, PPE, employee hub, certifications, AI assistant, shift replacement, handover and subscription APIs are not supported features of this release.

## Operational analytics and reconciliation

### Operational change management

Changes before and after the 15:00 reporting cut-off are stored as separate counts for a group and service date. Recorded values are retained separately from actual attendance. A missing count is not treated as a confirmed zero. Review both change categories and any unresolved attendance selections before reporting management totals.

### Staffing reconciliation

The application selects the staffing plan effective on the service date and compares each required role with the selected attendance report. Role shortages are calculated as `max(0, required - actual)` and summed across roles; a surplus in one role does not cancel a shortage in another.

- A confirmed attendance or standalone shortage link takes precedence over the latest candidate of its type. New competing submissions reopen review.
- Multiple competing submissions are never added together. Where no final report is selected, the latest is displayed provisionally and flagged for review.
- Missing staffing plans or required attendance values leave the role-based calculation unknown; an explicit reported total may still be available. Reported totals take precedence and disagreements are flagged for review.
- No-shows are explicitly reported facts, not inferred from staffing shortages.
- Change counts are not subtracted from final actual attendance a second time.
- Report fingerprints support duplicate-ingestion prevention, while revision checks protect edits to exception records.

These deterministic rules are implemented in [`backend/logic.py`](backend/logic.py) and the corresponding application endpoints in [`backend/main.py`](backend/main.py).

## System architecture

```mermaid
flowchart TD
    A[Windows or macOS launcher] --> B[Local FastAPI server]
    C[Web browser] <-->|Same-origin HTTP on loopback| B
    D[Manual entry or CSV import] --> B
    E[Authorised WhatsApp Web session] --> F[Optional Playwright collector]
    F -->|Paired bridge API| B
    B --> G[Validation and reconciliation]
    G --> H[(Local SQLite database)]
    H --> G
    G --> I[Dashboards and exceptions]
    G --> J[PDF, HTML and CSV reports]
    B --> K[Authentication, permissions and audit]
    I --> C
    J --> C
```

The diagram represents the v1.0.7 local deployment design, not a live cloud topology. The optional collector runs separately from the core server. The web application and desktop launcher maintain separate account systems. PostgreSQL configuration support exists in the codebase, but remote database connectivity and migration have not been verified for this release.

## Technology stack

| Layer | Technology / implementation |
| --- | --- |
| Application services | Python, FastAPI, Uvicorn |
| Web interface | HTML, CSS, JavaScript |
| Persistence | SQLAlchemy, SQLite; optional PostgreSQL driver |
| Analytics | Python-based deterministic validation and reconciliation |
| Message collection | Optional Playwright Chromium, HTTPX, paired bridge endpoints |
| Reporting | ReportLab, Matplotlib, CSV and HTML generation |
| Web authentication | Argon2 password hashing, sessions, recovery and role/permission checks |
| Launcher | Tkinter, local account management; macOS Keychain integration support |
| Distribution | Self-contained Windows setup payload and macOS `.app` bundle |

See [`requirements.txt`](requirements.txt), [`requirements-collector.txt`](requirements-collector.txt), [`requirements-macos-launcher.txt`](requirements-macos-launcher.txt) and [`requirements-dev.txt`](requirements-dev.txt) for dependency definitions. Version ranges are not a fully pinned reproducibility lockfile.

## Installation and quick start

### Prerequisites

- Windows or macOS (macOS 11 or later is declared in the app bundle; actual compatibility is not yet verified).
- Python 3.12 recommended; installer accepts Python 3.11-3.13 with Tkinter and pip. Use the official Python distribution from [python.org](https://www.python.org/downloads/).
- Internet connectivity for the initial installation of Python dependencies and optional Chromium.
- A local OS account with permission to write to its application data directory.
- A modern web browser. No external hosting account is required for the default SQLite workspace.

### Windows installation

1. Open the repository's **Releases** section and locate `v1.0.7`.
2. Download `RailOps_Intelligence_v1.0.7_Setup_Windows.cmd`.
3. Install Python from python.org with Tcl/Tk, pip and the Python launcher. Microsoft Store Python is not supported by this installer.
4. Run the downloaded setup file from a trusted location. The bootstrap verifies the payload, creates a private Python environment and installs core dependencies.
5. Complete the first-run configuration below.

If setup fails, read the displayed error and the private `installation.log`. To retain console output, open Command Prompt, change to the download directory and invoke the downloaded `.cmd` file from that existing terminal.

Default application directory:

```text
%LOCALAPPDATA%\RailOps Intelligence\v1.0.7
```

### macOS installation

1. Open the repository's **Releases** section and locate `v1.0.7`.
2. Download `RailOps_Intelligence_v1.0.7_Setup_macOS.zip` and extract it using Finder's Archive Utility.
3. Install Python 3.12 for macOS from python.org, including Tk support. The bundle also accepts compatible 3.11 and 3.13 installations.
4. Open `RailOps Intelligence.app` from the extracted folder. The application creates its own runtime and Python environment; internet access is required on first launch.
5. Complete the first-run configuration below.

The bundle is an unsigned development preview, not an Apple-notarised installer. If macOS blocks launch, confirm the origin and integrity of the package first, then use Apple's normal per-app approval process if authorised. Do not disable Gatekeeper globally. If the executable bit was lost during extraction, and only after verifying the source, open Terminal in the extracted directory and run:

```sh
chmod +x 'RailOps Intelligence.app/Contents/MacOS/RailOps'
```

For diagnostics, the same launcher can be run from the terminal:

```sh
'./RailOps Intelligence.app/Contents/MacOS/RailOps'
```

Default application directory:

```text
~/Library/Application Support/RailOps Intelligence/v1.0.7
```

### First-run configuration (both platforms)

1. Choose distinct launcher administrator and standard-user passwords of at least 12 characters. Initial launcher usernames are `admin` and `user`.
2. Sign in as the launcher administrator and create a separate web administrator account. The suggested web username is `railadmin`; choose your own password.
3. Store the generated web recovery code securely, offline. There are no universal default passwords.
4. Start the local web server using the launcher and open the workspace at [http://127.0.0.1:8011](http://127.0.0.1:8011).
5. Sign in using the web administrator credentials. Configure groups and staffing plans in Settings, then create any required web users in Access Centre.
6. Enter or import authorised data. Install the optional collector only if needed.

The v1.0.7 preview installer uses a separate version-specific workspace, including separate macOS pairing credentials, from v1.0.0, v1.0.1, v1.0.2, v1.0.3, v1.0.4, v1.0.5 and earlier branded installations. Do not assume that existing data or credentials are migrated automatically. Back up existing workspaces before any migration. Do not run multiple local servers on port 8011 simultaneously.

## Data collection and configuration

### Manual and CSV inputs

Configure operational group labels and effective dates before importing attendance records. Review imported service dates, group mappings, reported role counts and duplicate submissions. Retain the original source records where permitted and do not mix demonstration and live datasets.

### Optional WhatsApp collector

Install the collector through **Install / repair optional collector** in the administrator launcher. This installs the optional Python dependencies and Chromium. Use the database / WhatsApp control centre and WhatsApp Monitor to configure and pair an authorised collector with the local backend. Keep pairing keys and browser profiles private.

This release uses browser-based collection, not the official WhatsApp Business Cloud API. Browser changes, authentication expiry and chat layout differences may interrupt collection. The v1.0.7 collector accepts an identifiable active Groups filter or explicit group-row identity, plus exact configured title and matching header. Unsupported layouts may still prevent collection. Duplicate configured titles and multiple eligible visible matches are rejected; uniqueness across a virtualised list is not guaranteed. Live compatibility is not verified. Dashboard preferences are stored in local browser storage, not synced across devices. Manual/CSV input remains available. Use only authorised accounts, groups and collection methods that comply with applicable platform terms and data protection requirements.

## Security and data governance

- Web roles: `admin`, `manager`, `operator`, `viewer`; effective permissions are checked by the backend.
- Separate launcher accounts control local startup and administrative actions. They are not a substitute for operating-system user isolation.
- Web passwords are hashed with Argon2; launcher passwords use PBKDF2. Recovery codes and pairing credentials must be protected.
- Audit records document supported administrative and operational actions. Do not assume the local audit database is tamper-proof against an OS administrator.
- Default binding is loopback only. Do not expose port 8011 directly to the internet or use this local preview as a public multi-tenant service.
- SQLite data is not encrypted by the application at rest. Apply device encryption, appropriate OS permissions, secure backups and retention controls.
- Never publish operational databases, personal information, credentials, recovery codes, logs, browser profiles, local environment files or private reports.

## Repository structure

```text
RailOps-Intelligence/
├── backend/                     API, persistence, analytics and security
├── collector/                   Optional browser collection and bridge client
├── frontend/                    Browser interface and styling
├── installer/
│   └── bootstrap.py             One-click installation bootstrap
├── database_setup.py            Database configuration utility
├── desktop_accounts.py          Local launcher accounts
├── collector_start.py           Local pairing validation
├── desktop_platform.py          Platform launch and icon helpers
├── desktop_oneclick.py          Cross-platform application lifecycle
├── launcher.pyw                 Windows launcher source
├── launcher_secrets.py          Credential management logic
├── macos_keychain.py             macOS credential storage integration
├── macos_launcher.py             macOS launcher source
├── requirements*.txt            Dependency definitions
├── README_RAILOPS.txt            Original release instructions (adapted)
├── README.md                    Project documentation
├── CHANGELOG.md                 Release history
├── CITATION.cff                 Citation metadata
├── LICENSE                      Licence terms, subject to publication rights
├── NOTICE                       Attribution and third-party notices
└── .gitignore                   Runtime and credential exclusions
```

Installers are distributed as release assets rather than committed as opaque payloads in the source tree. The bootstrap source expects a packaged payload and checksum; it is not a standalone setup executable.

## Validation and reproducibility

### Local smoke checks

Once the launcher has successfully started the server, run one of the following in a terminal:

**Windows PowerShell**

```powershell
Invoke-RestMethod http://127.0.0.1:8011/api/health
```

**macOS**

```sh
curl -f http://127.0.0.1:8011/api/health
```

The response should identify RailOps Intelligence, build `railops-1.0.7` and status `ok`. The development API documentation is available at `http://127.0.0.1:8011/api/docs` when the server is running in development mode.

Use a separate empty test workspace to check administrator login, group creation, a synthetic attendance report, a staffing plan, competing report selection, report generation and logout. Verify missing metrics remain unknown, explicit zero values remain zero and role shortages reconcile correctly. Do not use live operational records for public demonstrations.

### Diagnostic locations

Inside the application directory, `installation.log` records bootstrap errors; `server.log` records local server output; `collector-installation.log` records optional collector installation output if that procedure has run. The default database is `runtime/data/web_pilot.db`. Review logs locally and redact private paths, account details and messages before sharing.

### Verification status

| Check | Status |
| --- | --- |
| Source syntax and archive integrity | Static checks performed during retrospective packaging |
| Installer payload consistency | Embedded application files checked against the source snapshot |
| Native Windows installation | Not verified by the packaging environment |
| Native macOS installation | Not verified by the packaging environment |
| Live WhatsApp collection | Not validated for this snapshot |
| Remote PostgreSQL/Neon connection | Not validated for this snapshot |
| Performance, security audit and production acceptance | Outstanding |

This snapshot does not include a standalone regression test suite or benchmark report. No measured time savings, reliability percentages or user adoption figures are claimed here.

## Development history and roadmap

The local application builds on an earlier operational analytics foundation. This repository consolidates archived releases into a dedicated version-controlled distribution. v1.0.7 is a retrospectively prepared neutral-branded snapshot; packaging and publication dates may differ from the original development dates. Keep original records of development and disclose subsequent packaging changes when citing historical work.

| Milestone | Development direction | Status in v1.0.7 |
| --- | --- | --- |
| Local application foundation | Launcher, web interface, analytics, access controls | Included |
| Startup and collector improvements | Coordinated lifecycle; expanded group lookup and diagnostics | Included in part |
| Interface and executive reporting | Responsive login, themes, chart refinements and executive reports | Included |
| Staffing workflow refinements | Stronger exception handling and reconciliation | Included |
| Reliability and recovery | Backup, recovery and operational hardening | Subsequent development |
| Cloud architecture | Hosted deployment, managed database and API integration | Outside this release |

See [CHANGELOG.md](CHANGELOG.md) for release-specific history. Roadmap items are not claims of completion in v1.0.7.

## Responsible use and limitations

RailOps Intelligence supports operational review and decision-making; it does not replace safety procedures, statutory reporting, competent personnel, verified attendance records or managerial judgement. Do not use provisional or incomplete metrics as definitive workforce figures. Safety alerts are workflow records, not an emergency notification service. Keep human oversight and independent verification for safety-critical decisions.

This is a development preview for a local single-organisation workspace. It has not undergone production security certification, native cross-platform acceptance testing or independent operational validation for this snapshot. Demonstration data must be labelled synthetic and must not be interpreted as real operational performance. No affiliation or endorsement is implied by this documentation.

## Citation and licence

### Citation and contribution transparency

Please use [CITATION.cff](CITATION.cff) to cite this software. Suggested citation:

> De Silva, S. (2026). RailOps Intelligence (Version 1.0.7) [Computer software].

Developer attribution: Samudra De Silva. AI assistance was used in software development and documentation. Attribution is not a statement of sole copyright ownership or independent external validation.

### Licence and attribution

See [LICENSE](LICENSE) for the Apache License 2.0 text and [NOTICE](NOTICE) for attribution and third-party licensing information. The licence applies only to materials for which the applicable rights holders have authorised distribution under those terms. Third-party dependencies retain their respective licences. Obtain any required source-code and distribution permissions before publishing or redistributing the project, including rights to the supplied railway login artwork (`frontend/railops-login-art.webp`).

### Reporting issues

Use the repository's Issues section, if enabled, for non-sensitive reproducible defects. Include the application version, operating system, Python version, expected behaviour and a redacted error message. Never attach private databases, unredacted logs or authentication details to a public issue.
