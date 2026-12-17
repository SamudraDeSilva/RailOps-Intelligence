# Local setup and validation - v1.0.7

## Requirements

- Windows or macOS; Python 3.12 from python.org with Tcl/Tk, pip and venv (3.11-3.13 supported by the bootstrap; no Microsoft Store Python). Internet is required for dependency installation.
- Extract the macOS ZIP with Archive Utility; double-click RailOps Intelligence.app. On Windows, run the downloaded `.cmd` directly. macOS bundle is unsigned/not notarised; verify its checksum and follow organisational security policy. Do not bypass security policies.
- Windows and macOS installers embed the same application payload and SHA-256 check; dependencies are downloaded, not bundled as offline binaries.

## First launch

1. Choose distinct launcher administrator and standard-user passwords (12+ characters).
2. Sign in as launcher admin, initialise the separate web administrator and keep the recovery code private.
3. Start the local service and open the browser at `http://127.0.0.1:8011`. Keep the service bound to loopback. Do not expose it to the internet.
4. Configure groups, staffing rules and authorised data imports. For optional collector support install `requirements-collector.txt` and Playwright Chromium inside the private Python environment; configure pairing through the relevant application controls. Use only authorised accounts and groups. Configure exact unique group titles, date order and browser mode in the Control Centre. The collector requires a verified Groups filter or explicit group-row identity, an exact configured title and matching header. Unknown layouts or unsupported labels may prevent collection. Verify exact unique group titles and test with authorised synthetic data.

## Local storage and isolation

Windows: `%LOCALAPPDATA%\RailOps Intelligence\v1.0.7`. macOS: `~/Library/Application Support/RailOps Intelligence/v1.0.7`. Each archived release creates a separate workspace and account set. No automatic migration or in-place upgrade of a previous release is supported by these retrospective installers. Stop any earlier edition before launching another because they share port 8011. Do not copy live data or reuse a separate organisation's database. Back up existing installations independently.

## Source setup

Extract the source to a dedicated working folder named `runtime` inside a new test directory. Create and activate a virtual environment, then `python -m pip install -r requirements.txt` (macOS also `python -m pip install -r requirements-macos-launcher.txt`). Run `python desktop_oneclick.py` from that folder. Source setup is for development; use the matching installer for ordinary evaluation.

## Acceptance

Test first-run accounts, permissions, filters, reporting, and database creation with synthetic data. Verify reported and calculated shortage totals, independent source selections, review conflicts and stale candidate rejection. For collection verify authorised group identification, pairing, and duplicate/exception handling. Native Windows/macOS launch, dependency downloads, live WhatsApp/browser flows and actual Neon connectivity remain unverified for these repackaged builds. Local launcher accounts are not OS-level or cross-device security. Keep manual checks for staffing and safety decisions.
