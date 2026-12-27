# Mailouts: brief for a design conversation

Written 2026-12-24 to be read cold, without any earlier conversation. It
collects what has been said, what the code offers today, and what is still
open. **Nothing here is built, and suggestions are marked as suggestions.** The
product owner has a direction in mind, so start by asking for it.

Background: [event_registration_and_mailing.md](event_registration_and_mailing.md)
(provider research, transactional versus marketing mail) and
[architecture.md](../architecture.md). Where they differ on mailouts, this
file is newer.

## Holding the conversation

The owner wants to talk this through by voice.

- Ask what they have decided before proposing anything.
- Ask one short question at a time. Read no tables or code aloud.
- Say back what you understood before moving on.
- Establish that the feature is worth building before its details. The owner's
  own rule is to verify value before building more.
- End with a short PRD in Markdown, built in phases.

## What the owner has asked for

- Mail groups of people signed up for an event, such as those who have not paid.
- Filter on any option: event, session, ticket type and so on.
- Save a filter as a reusable "smart email list", or use it once on the spot.
- Mark each mail with a type, such as advertisement or required information.
  The type acts as an extra filter for people who have unsubscribed.
- Ask for consent to stay on a list, and possibly in categories such as "past
  event visitor" that outlive an event's own data.
- Leave room for more email providers, and other channels such as SMS, later.
- Have a template for subprocessor agreements.

They see it as a big project with some good foundations.

## What exists on `main`

| Need | Where | Notes |
|---|---|---|
| Send one mail | `backend/notifications/emails.py`, `providers.py` | Plain text, one recipient, pluggable provider |
| Send limit | `EMAIL_SEND_BUDGET_MAX` in `backend/config/settings/base.py` | 200 per 4 hours, shared by all mail |
| Registration mails | `backend/registrations/emails.py` | Verification, confirmation, payment instructions |
| Scheduled jobs | `backend/registrations/apps.py`, `tasks.py` | APScheduler, hourly. No task queue, by choice |
| Staff lists | `backend/registrations/admin.py` | Django admin, filters on status, event and balance |
| Subprocessor terms | `docs/legal/DPA_TEMPLATE.md` section 5 | Table, example row and 30-day notice rule |

There is no group mail, saved filter, marketing opt-in or unsubscribe today.

### Data a filter can use

| Filter | Source |
|---|---|
| Event, session | `EventTicket.event`, `SessionTicket.session` |
| Ticket type | `ticket_type` on both ticket models (empty on staff and imported tickets) |
| Extras and choices | `RegistrationExtra.extra`, `.choice`, `.quantity` |
| Registration status | `Registration.status` |
| Payment | `Payment.status`, `Payment.balance_subquery()` |
| Attendance | `backend/checkins/models.py` |

Who the mail goes to:

- A self-registered family has `Registration.contact_email`.
- An imported or staff-entered family has no registration. Reach it through
  its tickets and `Parent.email`, which may be empty.
- An unpaid registration is cancelled after 7 days (`PAYMENT_TTL_DAYS`), not
  deleted. An "unpaid" list has to say whether it includes those.

## Limits that hold whatever the design

1. **The current mail provider can't be used for group mail.** Simply.com's
   terms prohibit newsletters and bulk mail, and cap volume at about 300
   messages per 4 hours. A second provider is needed. Lettermint has been
   suggested, but its price and acceptable-use policy have not been checked.
2. **No health data in mail**, and none in filters. A gluten-free meal choice
   can hint at health, so show it only as a total.
3. **Advertising needs opt-in** as the safe default under Swedish marketing
   law, with an unsubscribe link in every send. Get legal review.
4. **Attending a church event may reveal religious belief**, so a "past
   visitor" list needs explicit consent.
5. **Anything new that stores an address** must be covered by retention,
   erasure and data export from its first version.
6. **Each send needs a result per recipient**, so staff can see who didn't get it.

## Suggestions so far, none decided

- **Build the filter and consent, buy the delivery.** A self-hosted tool such
  as listmonk keeps its own subscriber database, which would need syncing and
  its own retention.
- **Treat the filter as an "audience", not an email list.** The same filter
  could feed mail, a call list, a total or a printout.
- **Save the filter, not the people.** Run it again at send time, then log
  who received the mail.
- **Limit "required information" to people registered for that event.**
  Otherwise it becomes a way around unsubscribing.
- **Keep the "past visitor" contact separate from the family**: email, consent,
  date and notice version, so it can outlive the family's own data.
- **Possible order:** one-off mail to a filtered group at one event, saved
  filters, consent and advertising, then SMS.

### Uses found by looking at the demo events

| Output | Uses |
|---|---|
| Automatic mail | Payment reminder, place released or in review, reconfirm consent |
| Mail from staff | Packing info, leader briefing, schedule change, lost property, invitation to next year (opt-in only) |
| Call list on screen | Not cleared at the door, expected but not arrived, child not collected |
| Totals and printouts | Meal count, T-shirt sizes, who sleeps on site |

Six of the 14 need no message at all.

## Open questions

Ask the first three before the rest.

1. What have you decided since the last discussion?
2. What were your last three group mails, and who got them?
3. Which real event would use this first, and about how many people?
4. Who sends: you, coordinators or each organizer?
5. Is it for your own events only, or for Tryggare Moln customers too?
   Customers each need their own sender identity and consent list.
6. Has anyone asked for advertising, or only event information?
7. Does the first version need saved filters, or are one-off sends enough?
8. Should the filter also give call lists and totals?
