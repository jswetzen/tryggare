/** Amount with two decimals in the page's own language, e.g. "4 095,00". */
export function formatPrice(amount: number | string, locale: string | null | undefined): string {
  const value = typeof amount === 'string' ? parseFloat(amount) : amount;
  return value.toLocaleString(locale === 'sv' ? 'sv-SE' : 'en-GB', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
}

/** "kr" for SEK, like the rest of the form; any other currency keeps its code. */
export function currencyLabel(currency: string | null | undefined): string {
  return !currency || currency === 'SEK' ? 'kr' : currency;
}
