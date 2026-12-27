# Changelog

All notable changes to this project are documented here.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
This project uses [Semantic Versioning](https://semver.org/) and is currently in alpha (pre-1.0).

---

## [Unreleased]

### Added
- `rescrub_anonymized_families` command: reports, and with `--apply` clears, personal data that earlier versions left on already anonymised families.
- Guardians get an email when their registration goes to staff review, and when it is cancelled, by staff or for lack of payment. Emails about a registration are written in the language it was made in.
- Mailouts, under Anmälningar in the menu and on each event's page: mail a filtered group of an event's people, with saved filters, a preview, background sending and a result per recipient. Off until a mail provider is marked as allowing bulk mail. Every mailout has an unsubscribe link, which does not affect mail about the registration.
- Safeguards for mailouts: invitations only reach people who ticked an optional box at registration, event information closes 30 days after the event, the organizer's postal address is in every mail, and mailouts pause when too many mails bounce or are reported as spam.
- A public page, `/invitations`, where anybody can agree to invitations without registering, confirmed by a mailed link. The link and a QR code to share are on the mailout page.
- Mail providers, including Lettermint and a mail server on your own network (`docs/local-mail-server.md`), are set up in Django admin. `EMAIL_*` in the environment creates the first one when there is none, and is not read after that. Passwords are stored encrypted with a key from `SECRET_KEY`. A deployment without a provider logs an error instead of refusing to start.
- Test mode for mail, in Django admin: only listed addresses get mail, and the rest is captured, shown as captured and never as sent, and readable by superusers for a week. Demo mode uses the same capture, with no addresses.
- The payment email and payment status page state the deadline, and guardians who have not paid get one reminder two days before it.

### Fixed
- Email that is dropped (send budget used up, or email not configured) is no longer reported as sent. Guardians see it on the submit and verification pages and can ask for a new email at once, and staff get a warning.
- A payment that arrives just as an unpaid registration is cancelled is no longer overwritten by the cancellation. Automatic and staff cancellations now leave an audit log entry.
- Anonymising or erasing a family now also clears the registration contact address, parents' health notes, external ticket codes, and names, IP addresses and sessions in the audit log. Import runs lose their source file and names after `IMPORT_RUN_RETENTION_DAYS` (default: `DATA_RETENTION_DAYS`).
- The GDPR data export was missing allergy and health notes, registrations, tickets, extras and payments.
- Families that never check in are now anonymised too, and a family with a ticket or live registration for an event that has not ended is never anonymised. The retention dry run shows why families are kept.

### Changed
- Repository structure cleaned up for open-source release: root-level design docs moved into `docs/`, internal task-tracking files removed, historical phase reports pruned from `docs/`. `DEFERRED_TASKS/` renamed to `docs/roadmap/`. `agent-tools/` is now a gitignored scratch directory; reusable dev scripts live under `scripts/`.

### Planned
- QR scan overlay for check-in (bulk scan flow refinement)
- Undo checkout action

---

## [0.6.0] — 2026-03

### Added
- QR scan overlay for check-in: scan a ticket's QR code to look up a child directly
- SNMP-based printer status for Brother QL network backend (more reliable than USB polling)
- Label size auto-detection and dimension improvements
- Print completion feedback in printer client

### Changed
- Printer client: switched to SNMP status readback for network printers

---

## [0.5.0] — 2026-01

### Added
- Label printing integration: Brother QL printer support via `printer-client/`
- Print queue page: view pending/completed print jobs, assign printers
- WebSocket-driven auto-print: label prints automatically on check-in when a printer is selected
- Printer model with online/offline tracking and 30-second heartbeat timeout
- PrintJob model with status lifecycle (pending → assigned → completed/failed)
- 14 unit tests for Printer/PrintJob models

---

## [0.4.0] — 2025-12

### Added
- FestivalPro data import: parse and import family/child data from FestivalPro booking exports
- Planning Center import: fetch families and children via Planning Center API
- Import source management UI (admin only)
- Raw source data stored on import records for debugging

### Fixed
- FestivalPro parser: duplicate-key age field handling, various parsing edge cases

---

## [0.3.0] — 2025-11

### Added
- Full internationalization (i18n): Swedish and English throughout frontend and backend
- Language switcher in UI
- Localized error messages on login, import, and check-in flows
- Swedish set as default language
- Norwegian translation stubs (partial)

---

## [0.2.0] — 2025-11

### Added
- Event and Session models: children are checked in to specific sessions
- One-child-per-session enforcement (business rule)
- Ticket model linking children to sessions
- UUID QR tokens: each child gets a cryptographically secure token
- Public read-only QR page (`/qr/<token>/`) — no login required
- Real-time sync: WebSocket via Django Channels broadcasts check-in/out events to all open stations
- Valkey (Redis-compatible) channel layer for WebSocket broadcast
- Audit log: every check-in/out action attributed to a staff member with timestamp

---

## [0.1.0] — 2025-11

### Added
- Initial Django 5 + SvelteKit scaffold
- Family, Parent, and Child models with REST API
- Staff authentication (Django session-based)
- Check-in and check-out workflows with business logic enforcement
- Multi-station support: any logged-in staff member can check in/out from any browser
- Django admin interface for data management
- Docker Compose setup for development and production
- PostgreSQL 16 database
- Basic E2E test suite (Selenium)
