# RailOps Intelligence v1.0.7 - Pilot operations

## Workspace
One Click creates a separate v1.0.7 workspace under the RailOps Intelligence user directory. Stop other editions before starting because they use port 8011. Back up existing data separately. No automatic migration from v1.0.6 is provided.

## Backups
While the API runs, the pilot checks every five minutes whether a SQLite snapshot is due. Automatic snapshots are created at six hour intervals and verified with SQLite integrity and foreign key checks. Automatic snapshots older than 30 days are pruned after a successful new snapshot. Manual snapshots are retained. The application does not encrypt snapshots. Arrange secure off-device copies with your administrator. PostgreSQL requires provider-managed backups.

## Restore
Stop all web and collector processes. In the launcher administrator menu, open Restore database / rollback release and select a SQLite snapshot. Review the warning and type RESTORE. The operation requires matching schemas and an enabled administrator. It creates a safety snapshot, revokes restored web sessions and collector pairing, and invalidates report artifacts. Sign in with the snapshot administrator credentials, pair again and regenerate reports.

## Code rollback
The launcher can restore a verified code backup created by a subsequent payload change within the same workspace. Fresh installations have no code rollback snapshot. Data and configuration are outside code rollback. Review the current and prior release compatibility before starting restored code.

## Assurance
System Health provides a selected date coverage count and internal reconciliation checks for dashboard totals and CSV exports. Missing submissions do not imply overdue work. Check source reports during acceptance. Reporting Library can regenerate invalidated reports using their original scope.

## Recovery
The One Click launcher attempts up to three web restarts after unexpected process exits. The One Click collector supervisor retries failed processes with a valid local pairing and monitoring enabled. A running process can still be stalled. Review local logs and monitor actual imports. The verified group-only collector and port 8011 remain in use.

## Deployment
Use loopback access only. Python 3.11-3.13 with Tk, pip and venv is required, with internet access for dependencies. Python 3.12 is recommended. The macOS application is unsigned and not notarised. Obtain organisational approval for data collection and software distribution. Native launch and live collection require local acceptance testing.
