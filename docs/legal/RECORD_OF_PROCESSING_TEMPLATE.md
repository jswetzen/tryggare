# Record of Processing Activities (Registerförteckning) — {{ORGANISATION_NAME}}

*Template — replace placeholders, delete what doesn't apply, and review before
relying on it. Last updated: {{DATE}}.*

GDPR Art. 30 requires a written record of how you process personal data, to be
shown to the supervisory authority (IMY in Sweden) on request. You don't
publish it or send it in.

## Which part to fill in

| You are | Fill in |
|---|---|
| The organisation holding the events (the controller), self-hosted or hosted | Part A |
| Someone who hosts Tryggare for other organisations (the processor) | Part B |
| Both | Part A for your own events, Part B for the others |

This covers Tryggare only. Payroll, member registers, newsletters and similar
belong in the same record, but you have to add them yourself.

## Do small organisations need this?

*Checked 2026-12-25. Check again if you read this later.*

- **Current rule:** organisations with fewer than 250 employees are exempt only
  if the processing is occasional, unlikely to be a risk, and includes no
  special-category data. Tryggare holds allergies and medical notes, so the
  exemption does not cover it. See
  [IMY's guidance](https://www.imy.se/en/organisations/data-protection/this-applies-accordning-to-gdpr/maintain-a-processing-record/).
- **Coming change:** the EU's "Omnibus IV" regulation, adopted by the Council on
  11 December 2026, exempts organisations with fewer than 1,000 employees. It
  takes effect 20 days after publication in the EU's Official Journal. {{Confirm
  whether it has taken effect.}}
- **After the change:** a record is still required for any activity that is
  likely to be high risk. [`DPIA_TEMPLATE.md`](DPIA_TEMPLATE.md) treats
  children's health data in Tryggare as high risk, so keep at least rows 1–3 of
  Part A, or B.2 and B.3 if you are a processor. The rest may become optional.

---

## Part A — Controller (Art. 30(1))

### A.1 Who is responsible

| | |
|---|---|
| Controller | {{ORGANISATION_NAME, org. no.}} |
| Contact | {{NAME / ROLE, address, email, phone}} |
| Joint controller, if any | {{NAME and contact, or "None"}} |
| Data protection officer, if appointed | {{NAME and contact, or "None appointed"}} |

### A.2 Activities

Legal basis is not required by Art. 30, but is included so that the record can
be checked against the privacy policy.

| # | Purpose | People | Personal data | Legal basis | Recipients | Deleted |
|---|---|---|---|---|---|---|
| 1 | Registering families for events | Children, guardians | Names, date of birth, phone, email, relationship, tickets and choices | Art. 6(1)(f) | {{Hosting operator, or "None"}} | Anonymised after {{DATA_RETENTION_DAYS, default 1095}} days of inactivity |
| 2 | Keeping children safe: allergies and medical notes | Children, and guardians who give their own | Allergies, medical and behavioural notes, record of consent (**special category**) | Explicit consent, Art. 9(2)(a). Use in an emergency: Art. 6(1)(d), 9(2)(c) | {{Hosting operator, or "None"}}; whoever holds the child's label during the event | As row 1, or when consent is withdrawn. The record of consent is kept {{PERIOD}} |
| 3 | Checking children in and out and releasing them to the right adult | Children, guardians, staff | Times, session, staff member, who collected the child. Can reveal religious affiliation (**special category**) if you are a religious organisation | Art. 6(1)(f), and Art. 9(2)(d) where relevant | {{Hosting operator, or "None"}} | Names as row 1. Times and counts are kept without names |
| 4 | Payment for events {{delete if events are free}} | Guardians | Amount, method, status, reference code, notes | {{Art. 6(1)(f); Art. 6(1)(c) for accounting records}} | {{Bank, accounting provider}} | {{As required by accounting law}} |
| 5 | Email about a person's own registration {{delete if not used}} | Guardians | Name, email address, content, including payment details | Art. 6(1)(f) | {{EMAIL_PROVIDER}} | In Tryggare as row 1. At the provider: {{e.g. 28 days}} |
| 6 | Mailouts with event information {{delete if not used}} | Guardians registered for or holding a ticket to the event | Name, email address, content, delivery status, unsubscribes. Can reveal religious affiliation, as in row 3 | Art. 6(1)(f), and Art. 9(2)(d) where relevant | {{EMAIL_PROVIDER}} | In Tryggare as row 1. At the provider: {{e.g. 28 days, delivery events 90 days}}. Unsubscribed addresses are kept as hashes until the person allows mailouts again |
| 7 | Invitations to future events {{delete if not used}} | People who have agreed to them | Name, email address, wording agreed to, time and event, delivery status. Can reveal religious affiliation, as in row 3 | Consent, Art. 6(1)(a){{, and Art. 9(2)(a) where relevant}} | {{EMAIL_PROVIDER}} | Up to 3 years after consent, or 1 year after withdrawal if sooner. List of who was sent an invitation: 1 year. At the provider: as row 6 |
| 8 | Staff accounts and audit log | Staff, volunteers | Name, username, actions, time, IP address, session | Art. 6(1)(f) | {{Hosting operator, or "None"}} | Accounts: {{when the assignment ends}}. Log: {{AUDIT_LOG_RETENTION_DAYS, default 1095}} days |
| 9 | Importing registrations from another system {{delete if not used}} | Children, guardians | The imported file and an import log | As rows 1 and 2 | {{Source system, e.g. Planning Center}} | File and names after {{IMPORT_RUN_RETENTION_DAYS, default as row 1}} days |

Backups contain the same data and are kept for {{MAXIMUM BACKUP AGE}}.

### A.3 Processors

| Company | What for | Agreement | Where |
|---|---|---|---|
| {{HOSTING_OPERATOR}} | Running Tryggare | {{DPA, date}} | {{COUNTRY}} |
| {{EMAIL_PROVIDER, e.g. Lettermint B.V.}} {{only if you hold the account; if you are hosted, write "sub-processor of HOSTING_OPERATOR"}} | Sending email | {{DPA, version date, where the copy is saved}} | {{e.g. the Netherlands and Germany}} |

### A.4 Transfers outside the EU/EEA

{{None. / Country, recipient and safeguard under GDPR Chapter V.}}

### A.5 Security measures

Individual staff accounts with roles, audit logging, automatic anonymisation,
TLS in transit, no health data on labels or in email. {{Add encryption at rest,
backups and access to the server.}} Details: {{DPIA §6 / the operator's technical
annex}}.

---

## Part B — Processor (Art. 30(2))

For whoever hosts Tryggare for others. Art. 30(2) asks for less than Part A,
because the purposes are the customers' to record.

### B.1 Processor

| | |
|---|---|
| Processor | {{OPERATOR_NAME, org. no.}} |
| Contact | {{NAME / ROLE, address, email, phone}} |
| Data protection officer, if appointed | {{NAME and contact, or "None appointed"}} |

### B.2 Customers and what is done for each

Filled in, this is a customer list. Keep it out of public repositories.

| Controller | Contact, and data protection officer if any | Processing carried out | DPA signed |
|---|---|---|---|
| {{CUSTOMER}} | {{NAME, email, phone}} | Hosting, backup and support of Tryggare: registration, check-in, allergies and medical notes {{, payments, registration email, mailouts, invitations, imports}} | {{DATE}} |

### B.3 Sub-processors

Keep this identical to [`DPA_TEMPLATE.md`](DPA_TEMPLATE.md) §5.1.

| Sub-processor | What for | Agreement | Where | Customers told on |
|---|---|---|---|---|
| {{"None", or e.g. Lettermint B.V.}} | {{Sending email}} | {{DPA, version date, where the copy is saved}} | {{e.g. the Netherlands and Germany}} | {{DATE, at least 30 days before first use}} |

### B.4 Transfers outside the EU/EEA

{{None. / Country, recipient, which customers, and safeguard under GDPR Chapter V.}}

### B.5 Security measures

See {{the technical annex, based on [`TECHNICAL_ANNEX.md`](TECHNICAL_ANNEX.md)}}.

---

## Keeping it current

Update the record when you start or stop using a provider, add a feature such as
mailouts, or change how long data is kept. Otherwise review it once a year.

**Responsible:** {{NAME / ROLE}} · **Last reviewed:** {{DATE}} · **Next review:** {{DATE}}
