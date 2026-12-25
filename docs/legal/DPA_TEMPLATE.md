# Data Processing Agreement (DPA / Personuppgiftsbiträdesavtal) — {{ORGANISATION_NAME}}

*Template — complete and have reviewed by a lawyer before signing. Applies to
the hosted/SaaS scenario described in [`DPA_NOTE.md`](DPA_NOTE.md) §2: a
third party (the "Processor") operates Tryggare on behalf of an organisation
(the "Controller"). If you self-host with no third-party operator, you don't
need this document — see `DPA_NOTE.md` §1. Last updated: {{DATE}}.*

---

**between**

**{{CONTROLLER_NAME}}** ("the Controller" / *personuppgiftsansvarig*)

**and**

**{{PROCESSOR_NAME}}**, org./reg. no. {{PROCESSOR_ORG_NUMBER}} ("the
Processor" / *personuppgiftsbiträde*)

---

## 1. Background and purpose

1.1 The Controller is responsible for children and their guardians attending
its events, and processes personal data about them, including special
category data (health data within the meaning of GDPR Art. 9 — allergies and
medical notes).

1.2 The Controller has engaged the Processor to provide the Tryggare child
check-in service.

1.3 This Agreement governs the Processor's processing of personal data on the
Controller's behalf in accordance with GDPR Art. 28.

---

## 2. Subject matter, duration and purpose

2.1 **Subject matter:** the Processor processes personal data on the
Controller's behalf within the Tryggare service, as described in this
Agreement and the technical documentation referenced in §6.3.

2.2 **Purpose:** solely to provide the Tryggare service to the Controller,
comprising:

- Registration and storage of child and guardian records
- Check-in/check-out of children to timed sessions
- Display of safety-relevant information (allergies, medical notes) to
  Controller staff and, via the printed-label QR flow, to whoever collects a
  checked-in child
- Data-subject-rights support (export, erasure) on the Controller's instruction
- Email to guardians about their own registration (verification, confirmation,
  payment, cancellation) {{delete if the service sends no email}}
- Mailouts with event information, written and sent by the Controller's staff
  to people registered for or holding a ticket to an event, including handling
  of unsubscribes {{delete if mailouts are not used}}
- Invitations to future events, sent only to people who have consented, and
  keeping proof of that consent {{delete if invitations are not used}}
- Automated retention/anonymisation per §9

2.3 **Duration:** from signature until terminated with {{NOTICE_PERIOD, e.g.
three (3) months}} notice. On termination, §10 applies.

---

## 3. Type of personal data and categories of data subjects

3.1 **Categories of data subjects:** children attending the Controller's
events; their parents/guardians; the Controller's staff/volunteers with
system access.

3.2 **Types of personal data:**

- Child: first name, last name, date of birth, allergies, free-text
  medical/behavioural notes
- Guardian: name, phone number, email address, relationship to the child
- Staff/volunteers: user account (name, email address), action and access
  logs (timestamp, event, source IP, session ID)
- Operational: check-in/check-out timestamps, session, attending staff
  member, printed-label/QR history
- Payment (paid events only): payment status, amount, method, and
  reference code for manual Swish/Bankgiro verification — no card data,
  bank credentials, or third-party payment API is involved (see
  `docs/roadmap/payment_processing.md`)
- Email {{delete if the service sends no email}}: recipient name and address,
  subject and content, delivery status and, for mailouts, whether the address
  has unsubscribed (stored as a hash) or reported the email as spam
- Consent to invitations {{delete if not used}}: name, email address, the
  wording agreed to, when, and at which event

3.3 Allergy and medical-note fields are **special category data (health
data)** under GDPR Art. 9. The Processor acknowledges the heightened duty of
care this requires. See "Open questions" item 5 below for the specific
Art. 9 condition relied on.

3.4 Allergy and medical-note data shall not be included in email. The
Controller ensures that its staff do not write such data in mailouts.

---

## 4. Processor's obligations

The Processor shall:

a) process personal data only on the Controller's documented instructions and
not for its own purposes;

b) ensure that personnel with access to the data are bound by confidentiality
obligations;

c) implement the technical and organisational measures described in §6;

d) assist the Controller in responding to data-subject-rights requests (§7);

e) assist the Controller with personal data breach notifications (§8);

f) delete or return personal data on termination (§10);

g) make available the information necessary to demonstrate compliance and
allow for audits (§11);

h) inform the Controller promptly if, in the Processor's assessment, an
instruction from the Controller would infringe applicable data protection law.

---

## 5. Sub-processors

5.1 The Controller gives the Processor general written authorisation to
engage sub-processors, subject to this section. As of {{DATE}}, the Processor
engages the sub-processors in the table below and no others. All other
processing takes place on infrastructure operated directly by the Processor.

| Sub-processor | Purpose | Data categories | Location |
|---|---|---|---|
| {{"None", or one row per sub-processor: email provider, hosting provider}} | | | |

<!-- Any third party that carries the service's email is a sub-processor,
     whether it is Lettermint or the company behind an SMTP server. Only a
     mail server the Processor runs itself is not. Example row for
     Lettermint, checked 2026-12-25 against https://lettermint.co/dpa and
     https://lettermint.co/subprocessors. Check again before signing, then
     delete this comment:
| Lettermint B.V., Zwolle, the Netherlands | Delivery of email about registrations {{and mailouts}} | Recipient name and email address, message content, delivery and engagement events | EU. Its own sub-processors for email: UpCloud (Netherlands, hosting), OVH Cloud (Germany, encrypted backups), Postmastery (Netherlands, delivery monitoring) |
-->

5.2 The Processor shall give the Controller at least {{30}} days' written
notice of any new or replacement sub-processor, during which the Controller
may object. If the parties cannot resolve an objection, the Controller may
terminate this Agreement without penalty. When a sub-processor announces a
change among its own sub-processors, the Processor shall pass the notice on
without undue delay, and the Controller may object until the sub-processor's
own objection period ends.

5.3 The Processor shall bind each sub-processor by a written contract with the
same data protection obligations as in this Agreement (GDPR Art. 28(4)), and
remains fully liable to the Controller for any sub-processor's processing of
personal data.

5.4 Personal data is processed within the EU/EEA. A transfer to a third
country requires the Controller's documented instruction and a valid transfer
mechanism under GDPR Chapter V.

---

## 6. Technical and organisational security measures

6.1 The Processor shall implement and maintain appropriate technical and
organisational measures against unauthorised or unlawful processing, and
against accidental loss, destruction or damage, proportionate to the risk and
sensitivity of the data (GDPR Art. 32).

6.2 Measures currently implemented:

- TLS in transit ({{describe reverse-proxy/TLS termination}})
- Individual staff accounts — no shared or "event password" logins
- Role-scoped authentication on all endpoints except the single unauthenticated
  QR-lookup endpoint, which is intentionally time-boxed and rate-limited (see
  the DPIA §4 for the reasoning)
- Structured audit logging of both data mutations (check-in, check-out,
  label print, export, erasure) and record access/views, capturing user,
  source IP, and session — see `checkins/models.py` `AuditLog`
- Automated retention/anonymisation (`anonymize_expired_data`, driven by
  `DATA_RETENTION_DAYS` / `AUDIT_LOG_RETENTION_DAYS`)
- {{Database encryption at rest — describe your actual setup}}
- {{Backup encryption and access controls — describe your actual setup}}

6.3 Further detail is available on request in a technical annex (architecture
documentation, `docs/architecture.md`, and the DPIA at
[`DPIA_TEMPLATE.md`](DPIA_TEMPLATE.md)), treated as confidential by the
Controller.

---

## 7. Data subject rights

7.1 The Processor shall, on the Controller's request, assist in responding to
data subjects exercising their rights of access, rectification, erasure,
restriction, portability and objection.

7.2 In practice: the Controller (via authorised staff) can self-serve export
(`GET /api/families/{id}/export/`) and erasure
(`POST /api/families/{id}/erase/`) — both authenticated, staff-attributed, and
audit-logged.

7.3 The Processor shall not respond directly to a data subject without the
Controller's instruction, unless required by law.

---

## 8. Personal data breaches

8.1 The Processor shall notify the Controller without undue delay, and no
later than **{{24}} hours** after becoming aware of a personal data breach,
per the process in
[`BREACH_NOTIFICATION_PROCESS.md`](BREACH_NOTIFICATION_PROCESS.md). The
notification shall include, to the extent known: the nature of the breach,
categories/approximate number of data subjects and records affected, likely
consequences, and measures taken or proposed.

8.2 The Controller is responsible for notifying the supervisory authority
(IMY) within 72 hours under GDPR Art. 33, and data subjects under Art. 34
where required.

8.3 The Processor shall assist the Controller in investigating, mitigating
and remediating the breach.

---

## 9. Retention and deletion

9.1 Personal data is not retained longer than necessary for the purpose.

| Data type | Retention | Mechanism |
|---|---|---|
| Active family/child records | Until `DATA_RETENTION_DAYS` ({{value}}, default 1095 days) of inactivity | `anonymize_expired_data` scrubs PII in place |
| Audit logs | `AUDIT_LOG_RETENTION_DAYS` ({{value}}, default 1095 days) | Pruned automatically by the daily scheduled run (`--include-audit-logs` is always passed); the flag exists for manual/ad-hoc invocations of the command |
| Import runs | `IMPORT_RUN_RETENTION_DAYS` ({{value}}, defaults to `DATA_RETENTION_DAYS`) | The same daily run removes the source file and names, and keeps the counts |
| Families with an upcoming event | Never auto-anonymised while they hold a ticket or a live registration for an event that has not ended | Checked per family by the same daily run |
| Mailouts {{delete if not used}} | Recipient names and addresses follow the family record. Unsubscribed addresses are kept as hashes until the person allows mailouts again, so that an erased family is not mailed by mistake | Same daily run, and erasure on request |
| Consent to invitations {{delete if not used}} | Kept apart from the family record, so it outlives it: up to 3 years after consent was given, or 1 year after it was withdrawn if that is sooner. Names and addresses of people sent an invitation: 1 year after sending | Same daily run, and erasure on request |
| Email held by the sub-processor in §5.1 {{delete if none}} | {{e.g. for Lettermint: content and recipient address 28 days, delivery and engagement events up to 90 days, backups up to 14 days after deletion}} | Deleted by the sub-processor. Export and erasure in Tryggare do not reach these copies |
| Checked-in children | Never auto-anonymised while actively checked in | Safeguarding — always resolvable during an event |
| Backups | {{CONFIRM: state the actual maximum age a backup can reach under your rotation — daily/weekly/monthly tiers compound to a longer ceiling than any single number suggests; compute and state it explicitly}} | {{CONFIRM: rotation/pruning mechanism, e.g. keep-daily/weekly/monthly tiers plus the garbage-collection step that actually reclaims space}} |

9.2 The Controller is responsible for confirming these defaults meet its own
retention policy and adjusting the environment variables accordingly.

---

## 10. Deletion and return on termination

10.1 Within {{30}} days of termination, the Processor shall, at the
Controller's choice: (a) securely delete all personal data in the live/export
environment and confirm in writing, or (b) return the data in a commonly
readable format (the existing export endpoint produces JSON/CSV), after
which those copies are deleted.

10.1a {{CONFIRM: does this deployment's backup rotation naturally purge
everything within the §10.1 window, or is a longer window kept for
disaster-recovery reasons (e.g. weekly/monthly recovery points)? A blanket
"including backups" promise you can't actually keep is worse than an honest,
longer, disclosed one. If backups outlive §10.1's window, exempt them here
explicitly and state their own bounded ceiling instead — matching the figure
in §9's retention table and in TECHNICAL_ANNEX.md §2, so this clause and the
technical annex can't drift apart. On termination, no new backups should be
taken for that Controller, and existing ones should simply age out via the
standard rotation rather than requiring a manual early purge.}}

10.1b Copies of sent email held by a sub-processor are deleted within the
periods stated in §9, which may end after the §10.1 window.
{{Delete if there is no email sub-processor.}}

10.2 This obligation does not apply to data the Processor is required to
retain by law or order of a public authority.

---

## 11. Audit rights

11.1 The Controller may, on {{30}} days' written notice, audit or have a
mandated auditor audit the Processor's processing under this Agreement,
including inspection of relevant technical systems and documentation.

11.2 Audits are limited to once per twelve-month period unless a confirmed
incident justifies more, conducted so as to minimise disruption to the
Processor's operations, at the Controller's cost.

---

## 12. Governing law and disputes

12.1 This Agreement is governed by {{Swedish law}}.

12.2 Disputes are settled by negotiation in the first instance; failing that,
by {{the courts of ... / arbitration}}.

---

## 13. Miscellaneous

13.1 This Agreement, together with any technical annex provided under §6.3,
is the parties' entire agreement on the Processor's processing of personal
data and supersedes prior understandings on the subject.

13.2 Amendments must be in writing and signed by both parties.

13.3 If any provision is held invalid, the remaining provisions stay in force.

---

## Signatures

**Controller**

Name: _________________________ Organisation: {{CONTROLLER_NAME}}

Date: _________________________ Signature: _________________________

**Processor**

Name: _________________________ Organisation: {{PROCESSOR_NAME}}

Date: _________________________ Signature: _________________________

---

## Open questions and flags for legal review

1. **Contracting entity:** confirm whether {{sole trader / limited company}}
   is an appropriate Processor party for this Agreement — see the questions
   already sent to counsel in `docs/legal/TRYGGARE_MOLN_LAW_FIRM_REQUEST.md`.
2. **Notice periods and audit cadence (§5.2, §10.1, §11.2):** confirm the
   placeholder day counts are reasonable for your jurisdiction and risk
   appetite.
3. **Sub-processors (§5):** keep the table current, and tell existing
   Controllers {{30}} days before an email provider is first used, not after.
   A sub-processor may give you only 30 days' notice of its own changes
   (Lettermint does), so you cannot promise Controllers a full 30 days for
   those. That is why §5.2 treats them separately.
4. **Retention values (§9):** confirm `DATA_RETENTION_DAYS` /
   `AUDIT_LOG_RETENTION_DAYS` reflect a documented decision, not just the
   code defaults. Resolve §9's backup row and §10.1a together: if backups
   outlive the termination window, state their actual maximum age and make
   sure §9, §10.1a, and TECHNICAL_ANNEX.md §2 all state the same number.
5. **Art. 9 condition:** the health fields (allergies/medical notes) rest on
   explicit guardian consent — Art. 9(2)(a) — captured at registration and
   recorded per child (see DPIA §2 and the LIA); vital interests
   (Art. 9(2)(c)) covers only *using* the data in an actual emergency, not
   collecting it. The attendance/religious-affiliation dimension rests on
   Art. 9(2)(d), which does not allow disclosure outside the organisation
   without consent. An email about a church event can reveal the same thing to
   the email provider. The reasoning here is that a processor bound by Art. 28
   is not an outside party (Art. 4(10)); have counsel confirm it. Confirm
   that all of this holds for your specific deployment and jurisdiction
   before relying on it.
6. **Invitations to future events:** they rest on consent, Art. 6(1)(a). A
   religious organisation's invitation list can reveal religious belief, and
   Art. 9(2)(d) may not cover someone who has only attended once, so explicit
   consent, Art. 9(2)(a), is the likely condition. Have counsel check that the
   wording of the question is enough for that, and that the periods in §9 (3
   years and 1 year, fixed in the software) are justified.
