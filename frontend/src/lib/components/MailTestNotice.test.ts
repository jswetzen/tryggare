import { expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import { addMessages, init } from 'svelte-i18n';
import sv from '$lib/i18n/locales/sv.json';
import { apiClient } from '$lib/api/client';
import MailTestNotice from './MailTestNotice.svelte';

addMessages('sv', sv);
void init({ fallbackLocale: 'sv', initialLocale: 'sv' });

it.each([
  [0, /Inga mail skickas på riktigt/],
  [1, /Bara 1 godkänd adress får mail/],
  [2, /Bara 2 godkända adresser får mail/]
])('says who gets mail when %i addresses are listed', async (addresses, text) => {
  vi.spyOn(apiClient, 'get').mockResolvedValue({ on: true, addresses });
  render(MailTestNotice);
  expect(await screen.findByRole('alert')).toHaveTextContent(text);
});

it('says nothing when mail is sent as usual', async () => {
  const get = vi.spyOn(apiClient, 'get').mockResolvedValue({ on: false, addresses: 0 });
  render(MailTestNotice);
  await vi.waitFor(() => expect(get).toHaveBeenCalledWith('/mail-test-mode/'));
  expect(screen.queryByRole('alert')).toBeNull();
});
