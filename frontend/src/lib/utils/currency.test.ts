import { describe, expect, it } from 'vitest';
import { currencyLabel, formatPrice } from './currency';

describe('formatPrice', () => {
  it('follows the page language', () => {
    expect(formatPrice('4095.00', 'sv').replace(/\s/g, ' ')).toBe('4 095,00');
    expect(formatPrice(4095, 'en')).toBe('4,095.00');
  });
});

describe('currencyLabel', () => {
  it('writes SEK as kr and keeps other codes', () => {
    expect(currencyLabel('SEK')).toBe('kr');
    expect(currencyLabel('EUR')).toBe('EUR');
  });
});
