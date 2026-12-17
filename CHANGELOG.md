# Changelog

All notable changes to RailOps Intelligence will be documented in this file.

## [v1.0.7] - Production pilot

### Added and changed

- Add verified SQLite backups, offline restore and code rollback.
- Add reconciliation and coverage diagnostics and bounded process recovery.
- Regenerate invalidated reports in the reporting library.

## [1.0.6] - Staffing exception reconciliation and shortage recognition

### Added and changed

- Recognise explicit shortage totals, including zero, in operational messages; do not infer no-shows from shortages.
- Separate attendance and shortage-only submissions, retain independent selected sources and flag competing submissions or conflicting totals.
- Add period-wide review and candidate/revision checks; add nullable reconciliation fields through additive schema changes.
- Extend executive report commentary and CSV export with shortage provenance; retain prior reporting and dashboard features.
- Retain the v1.0.5 verified group lookup and single-group rotation instead of adopting the archived search-based collector and port regression. Exclude compiled caches and company logos.
- Preserve neutral branding, licensing, security exclusions and isolated version-specific installers. No automatic migration.

## [1.0.5] - Collector compatibility and diagnostics

### Added and changed

- Expand Groups control recognition and selected-state detection for alternative browser layouts.
- Permit group lookup without a confirmed filter only with explicit group-row evidence; preserve exact title and header checks and reject private identifiers and ambiguous visible matches.
- Expand bounded chat-list navigation and expose exact eligible match counts in collector diagnostics.
- Centralise current release metadata and backfill missing history without overwriting existing entries. Label database registration dates accurately.
- Preserve dashboard preferences, one-group rotation, reporting, themes and coordinated launchers from prior releases.
- Retain neutral branding, security exclusions and licence. Both installers contain matching checksum-verified source in separate v1.0.5 workspaces; no automatic data migration.
- Native installation and live WhatsApp/remote database compatibility remain unverified.

## [1.0.4] - Persistent dashboard filters and group rotation

### Added and changed

- Persist validated date ranges, group selection and permitted page per browser/account; improve selection of imported service dates and retain manual preferences.
- Share local collector startup settings across One Click and platform Control Centre launchers; use the launcher-managed Python interpreter.
- Attempt one configured group per scan cycle with bounded group-list navigation, exact title/header checks and fail-closed behaviour when the Groups filter cannot be confirmed.
- Update diagnostics and additive release history; retain the v1.0.3 reporting and theme features.

### Packaging and limitations

- Preserve neutral branding, documentation, licence and security exclusions. Both installers embed the same complete source in a separate v1.0.4 workspace; no automatic migration.
- Native installation, interactive browser acceptance, live WhatsApp collection and remote database connectivity remain unverified. The Groups filter may be unavailable on some WhatsApp layouts or languages.

## [1.0.3] - Executive reporting and theme management

### Added and changed

- Detailed executive PDF and offline HTML reports, with scorecards, operational charts, group-level registers and data-quality commentary. CSV exception reporting remains unchanged.
- Independent default/rail palette and light/dark appearance preferences.
- Updated pie charts, sparklines and daily trends, distinguishing missing observations using dashed segments.
- Updated RailOps report filenames, version metadata and additive application release history.

### Packaging and limitations

- Retain neutral product branding, security exclusions and prior documentation; exclude the company-specific logos from the supplied snapshot.
- Both setup packages embed the same checksum-verified full source payload in a separate v1.0.3 workspace. No automatic account or database migration.
- Native Windows/macOS installation, interactive browser acceptance and live external connectivity remain outstanding.

## [1.0.2] - Railway-themed login and interface improvements

### Added and changed

- Responsive split-screen authentication layout with railway artwork and a neutral RailOps product icon.
- Login-specific light/dark presentation, saved theme preference and light default.
- Updated input icons, responsive spacing and focus/reduced-motion styles; existing authentication, recovery and invitation controls retained.
- Updated API, launcher, diagnostics, citation and additive release history to v1.0.2.

### Packaging and limitations

- Preserve v1.0.1 neutral branding, coordinated collector lifecycle, existing documentation and security exclusions. The company logo supplied in the archived snapshot is not redistributed.
- Both setup packages embed the same checksum-verified full source payload and use a separate v1.0.2 workspace. No automatic data or account migration.
- Native Windows/macOS execution and live integration validation remain outstanding. Confirm rights to redistribute the supplied railway artwork and source before public release.

## [1.0.1] - Coordinated launcher and collector startup

### Added and changed

- Start the configured, authorised collector after local web service readiness; stop it before the server. Monitoring remains subject to the web administrator's configuration.
- Local pairing verification and version-specific browser session storage.
- Windows GUI interpreter helpers and neutral desktop/web application icon.
- Correct current version in API health, diagnostics, browser cache keys and additive release history.
- Preserve v1.0.0 documentation, licence and attribution; strengthen exclusions for runtime data and secrets.

### Packaging and limitations

- Windows CMD and macOS app bundle contain the matching full application payload and verify its SHA-256 checksum.
- v1.0.1 uses an isolated local preview workspace; existing v1.0.0 data and accounts are not automatically migrated.
- Native Windows/macOS execution and live integrations remain unverified. Retrospective packaging is separate from original development dates.

## [1.0.0] - Initial web application preview

### Added

- Locally hosted, browser-based operational dashboards and workforce analytics.
- Group and staffing plan configuration and manual CSV data import.
- Optional authorised operational data collection through a browser-based collector.
- Role-based web application access and independent local launcher accounts.
- Local SQLite workspace with optional database configuration.
- Windows and macOS launcher source and one-click Windows setup packaging.
- Administrator recovery codes and credential management.

### Repository and distribution preparation - 2026-12-09

- Prepared a brand-neutral source snapshot of the original v1.0.0 preview.
- Updated product labels, workspace paths and credential namespaces for a separate installation.
- Revised repository documentation and excluded installed databases, authentication data, logs and dependency environments.
- Revised Windows installer startup commands and embedded payload packaging.
- Prepared citation, licensing and attribution documentation for the repository.

### Known limitations

- This is a development preview, not a production-certified release.
- Native Windows and macOS execution, live browser and WhatsApp collection, and actual Neon connectivity require further validation.
- The neutral installation does not automatically migrate existing workspaces, credentials or data.

The original development date and subsequent repository publication date are distinct. The packaging date above records retrospective preparation, not the original development or deployment date.
