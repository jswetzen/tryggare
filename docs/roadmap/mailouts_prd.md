# Mailouts: product requirements

Draft 1, 2026-12-24. Build notes at the end added the same day. Based on a voice conversation with the product owner, the
[design brief](mailouts.md) and the code on `main`.

Items marked **Proposed** were not discussed. They are there to be accepted or
struck out.

## Summary

Staff can pick a group of people with a filter, save that filter, and send the
group an email. The filter runs again at every send, so the group is always
current. People who opt in can be invited to future events after their event
data has been anonymized.

**First event:** a weekend event with about 50 people.
**First mail:** "the event is starting soon", to everyone registered.

## Why

The mails that are needed today:

| Mail | To | Covered by |
|---|---|---|
| The event is starting | Everyone registered | Phase 1 by hand, phase 2 automatic |
| You haven't paid | Unpaid registrations | Automatic payment reminder, already built separately |
| Your unfinished registration will be removed | Unfinished registrations | Phase 2, see open question 4 |
| Registration for next year is open | People who opted in | Phase 3 |

The last one is a real case: a yearly event that doesn't use Tryggare yet
already invites earlier participants when registration opens. Nobody has asked
for other advertising.

## Decisions

1. **Filters are saved from the first version**, with some ready-made ones.
2. **A saved filter stores the rule, not the people.** It runs at every send.
3. **Mail is the only output for now**, but filters are built so the app can
   show the same group on screen later.
4. **All lists are visible to everyone with access** in that deployment.
5. **It is for hosted (Moln) customers too**, not only the owner's own events.
   A customer doesn't have to be a congregation.
6. **Nothing is shared between customers.** Each has its own deployment, its own
   mail provider account and its own sender.
7. **Every provider states whether it allows bulk mail.** Mailouts can't go
   through one that doesn't, such as Simply.com.
8. **The deployment's own mail server is the base option**, accepting that some
   mail won't arrive. A provider is used for better delivery.
9. **Email is required by default.** People without an address are shown to staff
   as a warning, never skipped silently.
10. **Staying on a list after the event needs opt-in.** It must survive the
    event's data being anonymized.

## Mail types

The type is chosen for each mailout and decides who may receive it.

| Type | Who can get it | Unsubscribe |
|---|---|---|
| Event information | Only people registered for that event | No. It is needed to take part |
| Invitation or advertising | Only people who opted in | Yes, a link in every mail |

Limiting event information to that event's participants stops it from being used
to get around an unsubscribe. The conversation left open exactly what can be
opted out of. This table is the safe default and **needs legal review**.

## Requirements

### Filters

- Filter on event, session, ticket type, extras, registration status, payment
  status and attendance. How they combine is under
  [The filter](#the-filter).
- Ready-made filters (**Proposed**): everyone at an event, everyone in a
  session, not fully paid.
- Cancelled registrations are left out unless staff include them
  (**Proposed**). Unpaid registrations are cancelled after 7 days, so this
  matters for the "not fully paid" filter.
- Health data is never available as a filter. Choices that can hint at health,
  such as a gluten-free meal, are left out too.

### Recipients

- Use the registration's contact email. For imported or staff-entered families,
  use the parent's email.
- Send one mail per address, even if several tickets match (**Proposed**).
- `Registration.contact_email` is already required. `Parent.email` is not:
  require it for at least one adult when staff add a family. Existing records
  and imports without one get a warning instead of being blocked.

### Writing and sending

- Plain text with a few fill-ins: name, event, date and place (**Proposed**).
  No template editor in the first version.
- Before sending, staff see the number of recipients, who can't be reached, and
  a filled-in example. They can send a test to themselves (**Proposed**).
- Every mailout keeps a result per recipient: sent, failed or no address. With a
  provider that reports back, bounced is added.
- Mail is sent in the background, and an interrupted send continues without
  mailing anyone twice.
- No health data in mail. The page reminds the writer.

### Who can send

| Sender | Can send |
|---|---|
| Coordinator, administrator | Mailouts for events, and create or edit filters |
| Organizer | Keep and use their own lists, see open question 3 |
| Volunteer | Nothing (**Proposed**) |
| Platform owner | Important notices, such as a data breach, see open question 5 |

### Providers

- Each provider has an "allows bulk mail" setting that is off by default. If the
  active one is off, the send button is disabled and says why.
- Everything sent as a mailout counts as bulk, however few recipients.
- Registration mail and mailouts can use different providers, so a problem with
  one doesn't stop the other.
- The current limit of 200 mails per 4 hours protects registration mail.
  Mailouts get their own limit (**Proposed**).

**Suggested provider: Lettermint** (Netherlands). Checked 2026-12-24 on its
[pricing page](https://lettermint.co/pricing): email data is hosted in the EU,
broadcast mail is included in all plans, and a data processing agreement
applies automatically. Free is 300 mails a month and one domain, which is about
six mailouts to 50 people. Starter is €10 a month for 10,000 mails. Brevo
(France) is the alternative. Swedish deliverability is untested for both.

Its [acceptable use policy](https://lettermint.co/acceptable-use) asks for
explicit consent from recipients and proof of it. Lettermint confirmed on
2026-12-25 that practical information may go to everyone registered for the
event without separate consent, as long as it promotes nothing.

### The lasting contact list

- An unticked box at registration: "Tell me when registration opens next time".
- Ticking it creates a contact record straight away, separate from the family:
  email, what they agreed to, when, and which wording they saw.
- Creating it at sign-up means nothing has to be moved later. Today,
  anonymization runs per family after a period of inactivity, not when an event
  ends, so there is no single "event finished" moment to hook a move to.
- The record survives anonymization, but an erasure request deletes it and a
  data export includes it.
- Unsubscribing takes one click and no login.
- For church events, being on the list can reveal religious belief, so the
  consent wording must be explicit.

### Privacy

- Filters store no personal data. Recipient results do, so they are covered by
  retention, erasure and export from phase 1.
- The provider is added to the subprocessor list in the customer's agreement
  before its first mailout, with the 30-day notice where it applies.

## User interface

Everything in this section is **Proposed**. It draws on how other tools solve
the same problem, checked 2026-12-24. That was from their documentation, and for
pretix also its source code. None of them was tried hands-on.

### What others do

| Tool | Worth copying | Worth avoiding |
|---|---|---|
| [pretix](https://github.com/pretix/pretix/tree/master/src/pretix/plugins/sendmail) (event tickets, also Django) | Fixed filter fields, not a rule builder. Preview is required before sending. The send button shows the recipient count. An old mail can be the start of a new one | One long form with every filter visible, and status names that need explaining |
| [pretalx](https://docs.pretalx.org/user/emails/) (conference talks) | One copy per person even if they match several times. Mail waits in an outbox for a last look | An outbox adds a step that a 50-person event doesn't need |
| [Planning Center](https://help.planningcenter.com/en/lists-overview.html) (churches) | Saved lists with a name, category and owner. Broken lists are flagged as needing attention | Rules that contain conditions, each with all, any or none. Lists have to be refreshed, so they can be out of date |
| [Mailchimp](https://mailchimp.com/developer/marketing/concepts/audiences/advanced-segments) and [Klaviyo](https://help.klaviyo.com/hc/en-us/articles/23336016762395.md) (marketing) | The number of matches is shown while the filter is being built | Nested groups of "and" and "or" |

**Conclusion:** follow pretix's fixed fields and required preview, add a live
count, and save the filter with a name. Don't build a general rule builder. It
is the part most likely to get messy, and people who don't write code often
misread mixed "and" and "or".

### The flow

A mailout has three steps on one page, under the event it belongs to.

1. **Who.** Start from a ready-made or saved filter, or from everyone at the
   event. Adjust it if needed. The count updates straight away: "47 people, 45
   addresses, 2 can't be reached". Each number opens the list of names.
2. **What.** Subject and text, with buttons that insert the fill-ins. Mail type
   is chosen here, with one line explaining who it can go to.
3. **Check and send.** A real recipient's filled-in mail, the filter as a
   sentence, and the count again. "Send test to me" is next to the send button,
   which says "Send to 45 addresses".

After sending, the page becomes the result: sent, failed and no address, with
names. "Use as a new mailout" copies the text and filter.

### The filter

- A short list of fields, each a multiple choice. Only event and session show
  at first. The rest are behind "Add filter".
- One rule for logic: several choices **in one field** mean "or", and
  **different fields** mean "and". There is no switch to learn.
- The filter is always shown as a sentence, such as "Everyone at Weekend camp
  who is confirmed and hasn't paid in full". The same sentence is on the saved
  list, in the preview and in the history.
- Saving is one button and a name. Trying out a filter never requires saving.
- Changing a saved filter shows where it is used, since phase 2 reminders
  depend on it.
- If something a filter points to is deleted, such as a ticket type, the list is
  marked "needs attention" and can't be sent to. It must never widen silently.

### Keeping the build simple

- **One filter, defined in one place.** A fixed set of allowed fields on the
  backend, each with its choices, its query and its sentence in Swedish and
  English. The screen draws itself from that set, so a new field is added once.
- Store a saved filter as field and choices, checked against that set. Never
  store a raw query.
- One function turns a filter into people, and another turns people into
  addresses. The count, preview, send, and later call lists and totals all use
  the same two.
- The page belongs in the app, not Django admin. Reuse the existing components,
  design it for a 390 px phone first as the
  [staff UI plan](staff_ui_plan.md) requires, and share the filter with the
  planned attendee roster.
- pretix is a reference for behavior only. Its license is AGPL with extra
  terms, so don't copy code without checking it.

### Before building the screens

Make a clickable mockup of the three steps and give it to a coordinator with one
task: "Remind everyone who hasn't paid." It passes if they can say who will get
the mail before pressing send, without help.

## Phases

### Phase 1: mail one event

Saved and ready-made filters, writing, preview, test mail, background sending,
result per recipient, the bulk setting, the server's own mail as base option,
Lettermint, and the email requirement. Event information only.

**Done when** the "event is starting" mail reaches the roughly 50 people at the
weekend event, staff can see who didn't get it, and a mailout through Simply.com
is refused.

### Phase 2: automatic reminders

Attach a mail to a saved filter and a time, such as three days before the event
starts. Uses the existing hourly scheduler.

**Done when** the start reminder goes out once, on time, without anyone pressing
send.

### Phase 3: invitations to next time

The opt-in box, contact list, invitation type and unsubscribe link. Needs the
legal review first.

**Done when** someone who opted in gets an invitation after their family's data
has been anonymized, and someone who unsubscribed doesn't.

### Later

Groups on screen (call lists, totals), SMS, designed templates.

## Before building

- The other change to the same mail code is merged. It already covers the payment reminder and reports failed
  sends.
- The current send function takes one recipient and returns nothing, even when
  the limit stops a mail. Mailouts need a real result back.

## Open questions

1. When is the weekend event? That decides whether phase 1 has to be cut down.
2. Can everyone's mail be sent to one adult per family, or should both parents
   get it?
3. Who is an "organizer"? Today's roles are volunteer, coordinator and
   administrator. Is it a coordinator, or a new role limited to certain events?
4. Which "unfinished" registration needs a warning before removal? Unpaid ones
   already get a reminder. Ones with an unconfirmed address are deleted after
   48 hours.
5. How does the platform owner reach all hosted customers? Deployments are
   separate, so this can't be an ordinary mailout. A list of customer contacts
   outside Tryggare may be enough.
6. Should a family without an email be stopped at the door, or let in with a
   warning?
7. Who opens and pays for each customer's Lettermint account?

## Build notes

Added while building phase 1. The backend is in `backend/mailouts/` and
`backend/notifications/bulk.py`, the screens in `frontend/src/routes/mailouts/`
and `frontend/src/lib/mailouts/`. The product owner chose to build the screens
before the mockup test above, so that test is still to be done, on the screens.

Where the code made the plan change:

- **A saved filter belongs to one event.** Its sessions and ticket types do.
  The ready-made ones work for every event.
- **There is no "place" fill-in**, since an event has no place in Tryggare. The
  fill-ins are `{name}`, `{event}` and `{dates}`.
- **A test mail goes to an address staff type in**, since staff accounts have no
  email address.
- **Extras can be filtered on, but not the choices within them.** Nothing marks
  which choices hint at health, so none is offered. T-shirt size is lost too.
- **Registrations with an unconfirmed address never get a mailout.** Anyone can
  type somebody else's address.

Settled provisionally, easy to change:

- One adult per family, open question 2: the address given at registration, or
  the first parent with an address if staff or an import added the family.
- Coordinators and administrators can send, open question 3.
- A mail that can't be sent within 24 hours is given up.
- Mailouts have their own limit, 200 mails per 4 hours unless set otherwise.

Found while making the mockup:

- **A mailout can't include each family's payment link or the amount left to
  pay.** Only the automatic payment reminder has the link. Add a fill-in if
  staff are to send reminders by hand.
- The fill-ins are English in the code. The screens show them in the staff
  member's own language, such as `{namn}`.

Added to the mockup after the product owner's first look, 2026-12-24:

- Step 1 starts from three groups: ready-made, saved, and last used. Last used
  shows the two latest filters from sent mailouts that aren't already ready-made
  or saved, so nothing extra is stored.
- Any other filter can be saved with a suggested name. Changing a saved filter
  only affects this mailout until staff choose "save the change" or "save as
  new". Saved filters can be renamed and deleted, with undo.
- With more than four saved filters, the three newest show first and the rest
  are behind "show all".
- The continue button stays in view and carries the live count.

Added while building the screens:

- A mailout is saved as a draft on the way to step 3, and when staff leave the
  page with something written.
- If the group changes between the check and the send, nothing is sent and staff
  are asked to look again.
- A finished mailout can be used as the start of a new one.

Changed when Lettermint was added, after the product owner asked for unsubscribing:

- **Every mailout can be unsubscribed from, event information too.** This
  replaces the "No" in the table under Mail types. It covers all mailouts from
  the deployment, never mail about the family's own registration or payment.
  Staff see who has unsubscribed, to tell them in another way.
- **Tryggare handles it itself for every provider:** the link, the page, the mail
  program's one-click button and the list. Lettermint's documentation says it
  [adds its own link only when a mail has none](https://lettermint.co/docs/platform/emails/newsletters-and-bulk-email).
  Check that with a test mail when the account exists.
- The list holds hashes of addresses, so it outlives erased and anonymized
  families. The links depend on `SECRET_KEY`: changing it breaks those in mails
  already sent.
- Lettermint reports bounces, complaints and unsubscribes to
  `/api/webhooks/lettermint/`. Complaints count as unsubscribing.
- The whole mail is in the language staff used while writing it, not the one each
  family registered in.

Moved to Django admin at the product owner's request:

- **Mail providers are rows in Django admin** ("Mailleverantörer"), for
  registration mail as well as mailouts. "Allows bulk mail" is set per provider.
  One provider carries registration mail and one the mailouts, possibly the same.
- `EMAIL_*` in the environment only creates the first one, at a start where there
  is none. Later changes there have no effect.
- Passwords, tokens and webhook secrets are encrypted with a key from
  `SECRET_KEY` and never shown again. A new `SECRET_KEY` means typing them again.
- A deployment without a provider now starts and logs an error, since the
  provider is added in the admin. It used to refuse to start.
- Only superusers can open the page, as with the AI provider.
- A server on the own network works too, without login, without encryption or
  with a certificate of its own: `docs/local-mail-server.md`.

Safeguards, added after the product owner's talk with Lettermint about its
[acceptable use policy](https://lettermint.co/acceptable-use), 2026-12-25:

- **A mailout is event information or an invitation.** Information reaches the
  event's participants and closes 30 days after the event, so that it can't be
  used to advertise the next one. Staff confirm on the last step that it is
  information. An invitation reaches only those who agreed, minus those already
  registered for the event it is about.
- **Consent is an unticked, optional box at registration**, shown only where
  mailouts can be sent. The exact wording, the time and the event are kept from
  the moment the address is confirmed. The wording lives in the backend
  (`mailouts/invitations.py`) so that the proof is what the person read.
- Lettermint asked that nobody who didn't tick the box gets an opt-in mail
  afterwards. Tryggare has no such mail.
- **A consent lasts three years** (provisional) unless it is renewed. It outlives
  the family's anonymization. An erasure request removes it and an export
  includes it. After a no it is kept one year as proof, unused, like the record of
  who got which invitation.
- **The organizer's postal address is in every mail**, also registration mail. It
  is set per provider, and mailouts are refused without it.
- **Mailouts pause themselves** at half of Lettermint's limits: 5 % bounces (three
  or more) or 0.05 % complaints in 30 days. With fewer than 2000 mails a month,
  one complaint is enough. A superuser starts them again. This relies on
  Lettermint's webhook: other mail servers don't report back.
- There is a fill-in for the registration link.
- **What holds a mailout back is shown on its page.** An address the server wants
  tried later is tried again for about 20 hours, while the others go on. A refused
  sender, a dead server or the limit holds back everybody and fails nobody. The
  mailout gives up when nothing has left for 24 hours.
- **Those who certainly did not get it can be tried again** from the result page.
  The ones who may have got it are left out.
- The check step covers the text too: if a colleague changes it, it has to be
  looked at again. It also says how long a big mailout takes.
- Test mails are logged, limited to 20 an hour per person, and never sent to
  somebody who has said no to mailouts.
- **Anybody can also agree on `/invitations`**, without registering. A mailed link
  confirms the address, and a button on the page saves the consent with its
  wording, time and that it came from the website. Nothing is stored before that.
  Coordinators find the link and a QR code under Utskick. Lettermint confirmed on
  2026-12-25 that this is fine, and that event information needs no opt-in.

Left for later: telling superusers about a pause by mail, and bot protection on
the public forms, which Lettermint recommends. The consent wording still needs legal review.

Not built yet: requiring an email when staff add a family (open question 6).
Lettermint has been tried with a real account (2026-12-26): a plain test and a
mailout test both reached the inbox. SMTP is off in a new Lettermint project and
has to be turned on under the project's API settings, or it answers "SMTP is
disabled for this project". Not tried yet: a full mailout, one-click
unsubscribing and the webhook, which need a public address.
