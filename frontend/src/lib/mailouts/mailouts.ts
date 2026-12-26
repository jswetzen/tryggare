/** Data and small pure helpers for /mailouts. The filter's rules live in the backend (mailouts/audience.py). */
import { apiClient } from '$lib/api/client';

/** Field -> chosen values. Several values mean "or", several fields "and". */
export type Criteria = Record<string, string[]>;

export interface FilterField {
  key: string;
  label: string;
  choices: { value: string; label: string }[];
}

/** A filter a new mailout can start from. */
export interface StartingPoint {
  name: string;
  criteria: Criteria;
  people?: number;
}

export interface SavedFilter extends StartingPoint {
  id: string;
  /** null when something the filter points to has been deleted. */
  sentence: string | null;
}

/** Decides who can get it: an event's people, or those who agreed to invitations. */
export type Kind = 'information' | 'invitation';

/** Why a started mailout stands still, though nothing has to be set up. */
export const WAITING = ['limit', 'server', 'sender_refused', 'retrying'] as const;
export type Blocked = 'not_configured' | 'bulk_not_allowed' | 'no_postal_address' | 'paused' | (typeof WAITING)[number];

export interface AudienceSetup {
  fields: FilterField[];
  presets: (StartingPoint & { key: string })[];
  saved: SavedFilter[];
  recent: (StartingPoint & { id: string; used_at: string })[];
  blocked: Blocked | null;
  /** Too long after the event for anything but an invitation. */
  information_closed: boolean;
}

export interface Person {
  /** First name, as the mail greets them. */
  name: string;
  family: string;
  email: string;
  /** Has unsubscribed from mailouts. */
  opted_out?: boolean;
  /** Who in the family the mail is about. */
  people?: string[];
}

export interface Audience {
  sentence: string;
  people: number;
  addresses: number;
  reachable: Person[];
  unreachable: Person[];
  /** What was shown, so that sending can be refused if it has changed since. */
  token: string;
}

export interface Preview extends Audience {
  example: { to: string; subject: string; body: string } | null;
  blocked: Blocked | null;
  /** About how long it takes. 0 when it can all leave now. */
  hours: number;
}

export type RecipientStatus = 'pending' | 'sending' | 'sent' | 'captured' | 'failed' | 'no_address' | 'opted_out';

export interface Mailout {
  id: string;
  event: string;
  event_name: string;
  kind: Kind;
  criteria: Criteria;
  sentence: string | null;
  subject: string;
  body: string;
  status: 'draft' | 'sending' | 'sent' | 'stopped';
  results: Partial<Record<RecipientStatus, number>>;
  /** Why one that is being sent stands still. */
  blocked: Blocked | null;
  /** How many of those who missed it can be tried again. */
  can_retry: number;
  created_at: string;
  queued_at: string | null;
  finished_at: string | null;
}

export interface Recipient extends Person {
  status: RecipientStatus;
  reason: string;
}

export type Draft = Pick<Mailout, 'event' | 'kind' | 'criteria' | 'subject' | 'body'>;

export const mailoutApi = {
  setup: (eventId: string): Promise<AudienceSetup> => apiClient.get(`/mailouts/events/${eventId}/audience/`),
  audience: (eventId: string, criteria: Criteria, kind: Kind): Promise<Audience> =>
    apiClient.post(`/mailouts/events/${eventId}/audience/`, { criteria, kind }),

  saveFilter: (event: string, name: string, criteria: Criteria): Promise<SavedFilter> =>
    apiClient.post('/mailout-filters/', { event, name, criteria }),
  changeFilter: (id: string, change: Partial<Pick<SavedFilter, 'name' | 'criteria'>>): Promise<SavedFilter> =>
    apiClient.patch(`/mailout-filters/${id}/`, change),
  deleteFilter: (id: string): Promise<void> => apiClient.delete(`/mailout-filters/${id}/`),

  /** Where anybody can agree to invitations. Null where mailouts are not allowed. */
  signupPage: (): Promise<{ url: string | null; qr: string | null }> => apiClient.get('/mailouts/signup-page/'),

  list: (eventId: string): Promise<Mailout[]> => apiClient.get(`/mailouts/?event=${eventId}`),
  get: (id: string): Promise<Mailout> => apiClient.get(`/mailouts/${id}/`),
  create: (draft: Draft): Promise<Mailout> => apiClient.post('/mailouts/', draft),
  update: (id: string, draft: Draft): Promise<Mailout> => apiClient.patch(`/mailouts/${id}/`, draft),
  remove: (id: string): Promise<void> => apiClient.delete(`/mailouts/${id}/`),
  preview: (id: string, to?: string): Promise<Preview> => apiClient.post(`/mailouts/${id}/preview/`, { to }),
  /** `captured` when test mode kept it from being sent. */
  test: (id: string, to: string): Promise<{ sent: boolean; captured?: boolean }> => apiClient.post(`/mailouts/${id}/test/`, { to }),
  send: (id: string, token: string): Promise<Mailout> => apiClient.post(`/mailouts/${id}/send/`, { token }),
  retry: (id: string): Promise<Mailout> => apiClient.post(`/mailouts/${id}/retry/`, {}),
  stop: (id: string): Promise<Mailout> => apiClient.post(`/mailouts/${id}/stop/`, {}),
  recipients: (id: string): Promise<Recipient[]> => apiClient.get(`/mailouts/${id}/recipients/`)
};

/** The machine-readable reason in a refused send, such as "audience_changed". */
export function refusalCode(error: unknown): string | undefined {
  const details = (error as { details?: { code?: unknown } } | null)?.details;
  return typeof details?.code === 'string' ? details.code : undefined;
}

export function sameCriteria(a: Criteria, b: Criteria): boolean {
  const plain = (criteria: Criteria) =>
    JSON.stringify(
      Object.keys(criteria)
        .filter((key) => criteria[key].length > 0)
        .sort()
        .map((key) => [key, [...criteria[key]].sort()])
    );
  return plain(a) === plain(b);
}

/** `criteria` with one choice switched on or off. An empty field is left out: it means everyone. */
export function withChoice(criteria: Criteria, key: string, value: string, on: boolean): Criteria {
  const values = (criteria[key] ?? []).filter((chosen) => chosen !== value);
  if (on) values.push(value);
  const { [key]: _old, ...rest } = criteria;
  return values.length > 0 ? { ...rest, [key]: values } : rest;
}

/** True when every choice still exists on the event. */
export function isWhole(criteria: Criteria, fields: FilterField[]): boolean {
  return Object.entries(criteria).every(([key, values]) => {
    const choices = fields.find((field) => field.key === key)?.choices ?? [];
    return values.every((value) => choices.some((choice) => choice.value === value));
  });
}

/** Only the choices that still exist. Never used without telling the person: it can widen the filter. */
export function existingChoices(criteria: Criteria, fields: FilterField[]): Criteria {
  const kept: Criteria = {};
  for (const { key, choices } of fields) {
    const values = (criteria[key] ?? []).filter((value) => choices.some((choice) => choice.value === value));
    if (values.length > 0) kept[key] = values;
  }
  return kept;
}

/** The chosen labels, as a suggested name. */
export function suggestName(criteria: Criteria, fields: FilterField[]): string {
  return fields
    .flatMap(({ key, choices }) =>
      choices.filter((choice) => criteria[key]?.includes(choice.value)).map((choice) => choice.label)
    )
    .join(', ')
    .slice(0, 100);
}

export const FILL_INS = ['name', 'event', 'dates', 'link'] as const;
export type FillIn = (typeof FILL_INS)[number];
/** What each fill-in is called in the writer's language. */
export type FillInWords = Record<FillIn, string>;

/** Stored text ({name}) as the writer sees it ({namn}). */
export function toShown(text: string, words: FillInWords): string {
  return FILL_INS.reduce((result, key) => result.replaceAll(`{${key}}`, `{${words[key]}}`), text);
}

/** The subject as a title for staff, who have no use for a fill-in there. */
export function titleOf(mailout: Pick<Mailout, 'subject' | 'event_name'>, words: FillInWords): string {
  return toShown(mailout.subject.replaceAll('{event}', mailout.event_name), words);
}

export function toStored(text: string, words: FillInWords): string {
  return FILL_INS.reduce((result, key) => result.replaceAll(`{${words[key]}}`, `{${key}}`), text);
}

/** The first {word} in stored text that cannot be filled in. Same rule as the backend's text.py. */
export function unknownFillIn(text: string): string | undefined {
  return [...text.matchAll(/\{([^{}\s]*)\}/g)].find(([, word]) => !(FILL_INS as readonly string[]).includes(word))?.[0];
}

export function fullName({ name, family }: Pick<Person, 'name' | 'family'>): string {
  return !family || name === family ? name : `${name} ${family}`;
}

export function formatDay(iso: string, locale?: string | null, withYear = false): string {
  return new Intl.DateTimeFormat(locale?.startsWith('sv') ? 'sv-SE' : 'en-GB', {
    day: 'numeric',
    month: 'long',
    ...(withYear ? { year: 'numeric' } : {})
  }).format(new Date(iso));
}
