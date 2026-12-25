# Data Processing Notes

*Template / guidance — adapt to your deployment. Last updated: {{DATE}}.*

This note covers the processor relationships that can arise when running
Tryggare. Which apply depends on how you deploy it.

## 1. Self-hosted (default)

If you run Tryggare on your own infrastructure and no third party operates it on
your behalf, you are the **sole controller** and no Data Processing Agreement
(DPA) with a Tryggare operator is required. You remain responsible for the
hosting environment (server, database, backups) and any infrastructure providers
you use — those providers may be your processors and may need their own DPAs.
An email provider is one of them (see §4).

## 2. Hosted / SaaS use

If you use a hosted version operated by a third party (or you operate a hosted
version for other organisations), that operator is a **processor** acting on the
controller's instructions. In that case you need:

- A **DPA** between controller and operator covering Art. 28 GDPR requirements
  (subject matter, duration, nature/purpose, data types, controller
  instructions, confidentiality, security, sub-processors, deletion/return,
  audit). See [`DPA_TEMPLATE.md`](DPA_TEMPLATE.md) for a signable draft.
- A **sub-processor list** (e.g. cloud hosting, managed database, email/SMS
  providers) with a process for notifying controllers of changes.
- Defined security measures and a breach-notification commitment (see
  `BREACH_NOTIFICATION_PROCESS.md`).

## 3. Import integrations

Tryggare can import family/registration data from external systems (see the
`imports/` app), e.g. **FestivalPro** and **Planning Center**. When you import:

- The source system is a separate controller/processor; confirm you have a lawful
  basis and the right to transfer that data into Tryggare.
- Store any API credentials securely (environment/secret storage, not in code).
- Record what is imported and when (the import history) as part of your
  accountability documentation.
- Apply the same retention/anonymisation to imported records as to any other.

Document the specific integrations you use, the data fields transferred, and the
controller/processor roles for each.

## 4. Email providers

Tryggare sends email through an SMTP server or, where the deployment supports
it, Lettermint. Whoever runs that server handles names, addresses and message
content for the controller. If you run the mail server yourself, nothing in
this section applies.

| Your setup | The email provider is | You need |
|---|---|---|
| Self-hosted (§1) | your processor | a DPA with the provider, and the provider in your privacy notice |
| Hosted (§2) | the operator's sub-processor | operator: a DPA with the provider, a row in `DPA_TEMPLATE.md` §5.1 and notice to every controller **before** first use; controller: the provider in its privacy notice |

In both cases, add the provider to your
[record of processing](RECORD_OF_PROCESSING_TEMPLATE.md).

**Lettermint** (checked 2026-12-25, verify before relying on it):

- Its [standard DPA](https://lettermint.co/dpa) is part of its terms and
  applies without a separate signature, also when you are yourself a
  processor. Save a dated copy.
- Email is processed in the EU. Keep a copy of the
  [sub-processor list](https://lettermint.co/subprocessors) too.
- It keeps message content and recipient addresses for 28 days and delivery
  and engagement events for up to 90 days. Backups can last 14 days after
  deletion. Erasing a family in Tryggare does not delete these copies. If
  someone asks for erasure, delete them at Lettermint as well or wait for them
  to expire, and say which.
- Open and click tracking is
  [off by default](https://lettermint.co/docs/platform/emails/tracking/introduction).
- Its DPA asks customers not to send special-category data without a lawful
  basis and safeguards.

**Whichever provider you use:**

- Never put allergies or other health details in an email.
- Keep open and click tracking off. Tryggare does not need it, and tracking
  in email generally requires the recipient's consent.
- Confirm that the provider's terms allow mailouts to many recipients.
