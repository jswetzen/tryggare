import { derived } from 'svelte/store';
import { t } from 'svelte-i18n';
import { FILL_INS, type FillInWords } from './mailouts';

/** What the fill-ins are called in the interface language. */
export const fillInWords = derived(
  t,
  ($t) => Object.fromEntries(FILL_INS.map((key) => [key, $t(`mailouts.token.${key}`)])) as FillInWords
);
