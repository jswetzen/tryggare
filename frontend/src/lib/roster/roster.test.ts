import { describe, it, expect } from 'vitest';
import { defaultEvent, formatKronor, parseFilter } from './roster';

const event = (id: string, start_date: string, end_date: string) => ({ id, name: id, start_date, end_date });

describe('defaultEvent', () => {
  const past = event('past', '2026-07-01', '2026-07-05');
  const next = event('next', '2027-07-01', '2027-07-05');
  const later = event('later', '2028-07-01', '2028-07-05');

  it('picks the next event, not the furthest one', () => {
    expect(defaultEvent([later, past, next], '2026-12-24')?.id).toBe('next');
  });
  it('keeps an event selected through its last day', () => {
    expect(defaultEvent([later, next], '2027-07-05')?.id).toBe('next');
  });
  it('falls back to the event that ended last', () => {
    expect(defaultEvent([past], '2030-01-01')?.id).toBe('past');
    expect(defaultEvent([], '2030-01-01')).toBeUndefined();
  });
});

describe('formatKronor', () => {
  it('groups thousands and shows öre only when there are any', () => {
    expect(formatKronor('1900.00').replace(/\s/g, ' ')).toBe('1 900 kr');
    expect(formatKronor('12.50').replace(/\s/g, ' ')).toBe('12,50 kr');
  });
});

it('treats an unknown filter in the address as "all"', () => {
  expect(parseFilter('owing')).toBe('owing');
  expect(parseFilter('nonsense')).toBe('all');
  expect(parseFilter(null)).toBe('all');
});
