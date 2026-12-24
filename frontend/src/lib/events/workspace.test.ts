import { describe, it, expect } from 'vitest';
import { formatDates, formatMoment, splitEvents, wallClock } from './workspace';

const event = (name: string, start_date: string, end_date = start_date) => ({ id: name, name, start_date, end_date });

describe('splitEvents', () => {
  it('puts the soonest coming event first and the latest past event first', () => {
    const { coming, past } = splitEvents(
      [event('b', '2027-08-01'), event('old', '2025-01-01'), event('a', '2027-07-01'), event('recent', '2026-01-01')],
      '2026-12-24'
    );
    expect(coming.map((e) => e.name)).toEqual(['a', 'b']);
    expect(past.map((e) => e.name)).toEqual(['recent', 'old']);
  });

  it('keeps an event under way, on its last day too', () => {
    const today = '2026-12-24';
    expect(splitEvents([event('now', '2026-12-20', today)], today).coming).toHaveLength(1);
  });
});

describe('times', () => {
  it('shows the Swedish clock time from the server, not the browser’s', () => {
    expect(wallClock('2027-06-20T23:59:00+02:00')).toBe('2027-06-20T23:59');
    expect(formatMoment('2027-06-20T23:59:00+02:00', 'sv')).toContain('23:59');
    expect(wallClock(null)).toBe('');
  });

  it('writes a date range in the interface language', () => {
    const camp = event('camp', '2027-07-01', '2027-07-05');
    expect(formatDates(camp, 'sv')).toMatch(/^1\D+5 juli 2027$/);
    expect(formatDates(camp, 'en')).toMatch(/^1\D+5 July 2027$/);
  });
});
