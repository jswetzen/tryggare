/** Data and small pure helpers for /roster, the coordinator's family list. */
import { apiClient } from '$lib/api/client';
import type { Event as AppEvent } from '$lib/api/types';

export interface RosterTicket {
  id: string;
  /** Null for a ticket created by staff or an import, which has no type. */
  type_name: string | null;
  /** Set for a single-session ticket, null for a pass to the whole event. */
  session_name: string | null;
  cancelled: boolean;
  age_mismatch: boolean;
}

export interface RosterPerson {
  id: string;
  name: string;
  is_child: boolean;
  /** Age on the event's first day; null for adults and unknown birthdates. */
  age: number | null;
  guardian_only: boolean;
  tickets: RosterTicket[];
}

export type BookingStatus =
  | 'pending_verification'
  | 'confirmed'
  | 'pending_payment'
  | 'pending_review'
  | 'cancelled';

export interface RosterBooking {
  id: string;
  reference_code: string;
  status: BookingStatus;
  contact_email: string;
  /** Decimal string. Negative is a credit; null means nothing to pay. */
  balance: string | null;
}

export interface RosterFamily {
  id: string;
  name: string;
  owed: string | null;
  bookings: RosterBooking[];
  people: RosterPerson[];
}

export const ROSTER_FILTERS = ['all', 'owing', 'awaiting', 'age'] as const;
export type RosterFilter = (typeof ROSTER_FILTERS)[number];

export interface RosterPage {
  count: number;
  has_more: boolean;
  counts: Record<RosterFilter, number>;
  results: RosterFamily[];
}

export function fetchRoster(
  eventId: string,
  { search = '', show = 'all', page = 1 }: { search?: string; show?: RosterFilter; page?: number }
): Promise<RosterPage> {
  const params = new URLSearchParams({ page: String(page) });
  if (search.trim()) params.set('search', search.trim());
  if (show !== 'all') params.set('show', show);
  return apiClient.get(`/events/${eventId}/roster/?${params}`);
}

export function parseFilter(value: string | null): RosterFilter {
  return ROSTER_FILTERS.find((filter) => filter === value) ?? 'all';
}

/**
 * The event someone opening the page most likely means: the one under way or
 * coming up next, otherwise the one that ended last. Dates are ISO strings, so
 * they compare as text.
 */
export function defaultEvent(events: AppEvent[], today: string): AppEvent | undefined {
  const byStart = [...events].sort((a, b) => a.start_date.localeCompare(b.start_date));
  return byStart.find((event) => event.end_date >= today) ?? byStart.at(-1);
}

const whole = new Intl.NumberFormat('sv-SE', { maximumFractionDigits: 0 });
const withOre = new Intl.NumberFormat('sv-SE', { minimumFractionDigits: 2 });

/** "1 900 kr" in either interface language, as in the rest of the product. */
export function formatKronor(amount: string | number): string {
  const value = Number(amount);
  return `${(Number.isInteger(value) ? whole : withOre).format(value)}\u00a0kr`;
}
