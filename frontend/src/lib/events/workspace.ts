/** Data and small pure helpers for /events, the list and one event's page. */
import { apiClient } from '$lib/api/client';
import type { Event as AppEvent } from '$lib/api/types';

export type WindowStatus = 'not_configured' | 'not_open_yet' | 'open' | 'closed';

export interface EventListItem extends AppEvent {
  registration_window_status: WindowStatus;
}

export interface RegistrationWindow {
  /** ISO time with the Swedish offset, or null. */
  registration_opens_at: string | null;
  registration_closes_at: string | null;
  registration_window_status: WindowStatus;
}

export interface SetupIssue {
  path: string;
  code: string;
  message: string;
  /** What the issue is about, such as "Biljettyp 'Barn'". */
  row?: string;
}

/** How the assistant's draft differs from what is saved; absent when it does not. */
type Change = 'added' | 'changed';

export interface EventSetup {
  sessions: { id: string; name: string; start_time: string; end_time: string; change?: Change }[];
  ticket_types: {
    id: string;
    name: string;
    price: string;
    capacity: number | null;
    is_active: boolean;
    is_hidden: boolean;
    change?: Change;
  }[];
  extras: { id: string; name: string; price: string; is_active: boolean; change?: Change }[];
  promo_codes: {
    id: string;
    code: string;
    uses_count: number;
    max_uses: number | null;
    is_active: boolean;
    change?: Change;
  }[];
  check: { errors: SetupIssue[]; warnings: SetupIssue[] };
}

export type SetupKind = Exclude<keyof EventSetup, 'check'>;

export interface EventOverview extends EventListItem, RegistrationWindow {
  /** Bookings, not people; cancelled ones are left out. */
  registrations: number;
  /** The assistant's unsaved draft while there is a usable one, else what is saved. */
  setup: EventSetup;
  draft: { stale: boolean; usable: boolean; removed: { kind: SetupKind; name: string }[] } | null;
  assistant: { status: 'ready' | 'blocked' | 'forbidden' | 'off'; blockers: string[] };
}

/** Which of the two pages about an event is on screen; see EventTabs. */
export type EventView = 'overview' | 'form';

const base = (eventId: string) => `/events/${eventId}`;

export const workspaceApi = {
  list: (): Promise<EventListItem[]> => apiClient.get('/events/'),
  create: (event: Omit<AppEvent, 'id'>): Promise<EventListItem> => apiClient.post('/events/', event),
  overview: (eventId: string): Promise<EventOverview> => apiClient.get(`${base(eventId)}/overview/`),
  copy: (eventId: string, name: string, startDate: string): Promise<{ id: string }> =>
    apiClient.post(`${base(eventId)}/copy/`, { name, start_date: startDate }),
  /** Opens or closes registration at this moment, by the server's clock. */
  switchRegistration: (eventId: string, action: 'open' | 'close'): Promise<RegistrationWindow> =>
    apiClient.post(`${base(eventId)}/registration-window/`, { action }),
  /** Times as typed, without an offset: the server reads them as Swedish time. */
  setWindow: (eventId: string, opens: string, closes: string): Promise<RegistrationWindow> =>
    apiClient.put(`${base(eventId)}/registration-window/`, {
      registration_opens_at: opens || null,
      registration_closes_at: closes || null
    })
};

export const STATUS_COLOR = {
  not_configured: 'secondary',
  not_open_yet: 'info',
  open: 'success',
  closed: 'warning'
} as const satisfies Record<WindowStatus, string>;

/** Coming and current events, soonest first, then past ones, latest first. */
export function splitEvents<T extends AppEvent>(events: T[], today: string): { coming: T[]; past: T[] } {
  const byStart = [...events].sort((a, b) => a.start_date.localeCompare(b.start_date));
  return {
    coming: byStart.filter((event) => event.end_date >= today),
    past: byStart.filter((event) => event.end_date < today).reverse()
  };
}

/** The clock time as written in the ISO string: what a datetime-local input takes. */
export const wallClock = (iso: string | null): string => iso?.slice(0, 16) ?? '';

const tag = (locale: string | null | undefined) => (locale?.startsWith('sv') ? 'sv-SE' : 'en-GB');

export function formatDates(event: Pick<AppEvent, 'start_date' | 'end_date'>, locale?: string | null): string {
  const format = new Intl.DateTimeFormat(tag(locale), { day: 'numeric', month: 'long', year: 'numeric' });
  // With a time and no offset, a date is read as local instead of UTC midnight.
  return format.formatRange(new Date(`${event.start_date}T12:00`), new Date(`${event.end_date}T12:00`));
}

/** Shows the Swedish clock time wherever the browser is; see `wallClock`. */
export function formatMoment(iso: string, locale?: string | null): string {
  return new Intl.DateTimeFormat(tag(locale), {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  }).format(new Date(wallClock(iso)));
}

const WINDOW_CODES = new Set(['registration_not_configured', 'registration_closed']);

/** The setup check without what the registration panel already says. */
export const setupWarnings = (event: EventOverview): SetupIssue[] =>
  event.setup.check.warnings.filter((issue) => !WINDOW_CODES.has(issue.code));

export const hasSetup = (event: EventOverview): boolean =>
  event.setup.ticket_types.length + event.setup.sessions.length + event.setup.extras.length > 0;
