import { describe, expect, it } from 'vitest';
import {
  existingChoices,
  fullName,
  isWhole,
  refusalCode,
  sameCriteria,
  suggestName,
  titleOf,
  toShown,
  toStored,
  unknownFillIn,
  withChoice
} from './mailouts';

const fields = [
  { key: 'session', label: 'Session', choices: [{ value: 's1', label: 'Fredag' }] },
  {
    key: 'payment',
    label: 'Betalning',
    choices: [
      { value: 'unpaid', label: 'Inte betalat hela' },
      { value: 'paid', label: 'Betalat hela' }
    ]
  }
];
const words = { name: 'namn', event: 'evenemang', dates: 'datum', link: 'anmälningslänk' };

describe('criteria', () => {
  it('are the same whatever the order, and an empty field is no field', () => {
    expect(sameCriteria({ a: ['1', '2'], b: ['3'] }, { b: ['3'], a: ['2', '1'], c: [] })).toBe(true);
    expect(sameCriteria({ a: ['1'] }, { a: ['1', '2'] })).toBe(false);
  });

  it('drop a field with its last choice', () => {
    const one = withChoice({}, 'payment', 'paid', true);
    expect(one).toEqual({ payment: ['paid'] });
    expect(withChoice(one, 'payment', 'paid', false)).toEqual({});
  });

  it('are not whole once a choice or a field is gone', () => {
    expect(isWhole({ payment: ['paid'] }, fields)).toBe(true);
    const broken = { payment: ['paid', 'gone'], other: ['x'] };
    expect(isWhole(broken, fields)).toBe(false);
    expect(existingChoices(broken, fields)).toEqual({ payment: ['paid'] });
  });

  it('suggest a name from their labels', () => {
    expect(suggestName({ payment: ['unpaid'], session: ['s1'] }, fields)).toBe('Fredag, Inte betalat hela');
  });
});

describe('fill-ins', () => {
  it('are shown in the language of the writer and stored in one form', () => {
    const stored = 'Hej {name}, {event} {dates}';
    expect(toShown(stored, words)).toBe('Hej {namn}, {evenemang} {datum}');
    expect(toStored(toShown(stored, words), words)).toBe(stored);
  });

  it('that do not exist are found, and other braces left alone', () => {
    expect(unknownFillIn('{name} {nam}')).toBe('{nam}');
    expect(unknownFillIn('{name} { hej }')).toBeUndefined();
  });

  it('become the event in a title', () => {
    expect(titleOf({ subject: '{event}, {name}', event_name: 'Lägret' }, words)).toBe('Lägret, {namn}');
  });
});

it('names a family without a parent once', () => {
  expect(fullName({ name: 'Berg', family: 'Berg' })).toBe('Berg');
  expect(fullName({ name: 'Eva', family: 'Berg' })).toBe('Eva Berg');
});

it('reads why a send was refused', () => {
  expect(refusalCode({ status: 409, details: { code: 'nobody' } })).toBe('nobody');
  expect(refusalCode({ status: 0, details: new Error() })).toBeUndefined();
});
