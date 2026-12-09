# Changelog

All notable changes to RailOps Intelligence will be documented in this file.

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
