import { beforeEach, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { addMessages, init } from 'svelte-i18n';
import { writable } from 'svelte/store';
import sv from '$lib/i18n/locales/sv.json';

const at = vi.hoisted(() => ({ page: null as unknown as { set: (value: unknown) => void } }));
vi.mock('$app/stores', () => {
  const page = writable<unknown>({ url: new URL('http://x/invitations') });
  at.page = page;
  return { page };
});

import Invitations from './+page.svelte';
import { apiClient } from '$lib/api/client';

addMessages('sv', sv);
void init({ fallbackLocale: 'sv', initialLocale: 'sv' });

const user = userEvent.setup();
let get: ReturnType<typeof vi.spyOn>;
let post: ReturnType<typeof vi.spyOn>;

beforeEach(() => {
  at.page?.set({ url: new URL('http://x/invitations') });
  get = vi.spyOn(apiClient, 'get').mockImplementation(async (url: string) =>
    url === '/proof-of-work/'
      ? { prefix: 'abc', digest: '56abfbd7d2ea606e667945422de5a368b8b0272b8f29081cb058b594dd7e3249', max: 0, token: 'signed' }
      : { label: 'Maila mig från Kyrkan', help: 'Säg nej när du vill.' }
  );
  post = vi.spyOn(apiClient, 'post').mockReset().mockResolvedValue({});
});

async function fillIn(name: string, email: string) {
  await user.type(await screen.findByLabelText(/Förnamn/), name);
  await user.type(screen.getByLabelText(/Mailadress/), email);
  await user.click(screen.getByRole('button', { name: 'Ja, maila mig inbjudningar' }));
}

it('shows what is agreed to, and says that the address must be confirmed', async () => {
  render(Invitations);
  expect(await screen.findByText('Maila mig från Kyrkan')).toBeInTheDocument();
  expect(screen.getByText('Säg nej när du vill.')).toBeInTheDocument();
  await fillIn('Anna', 'anna@example.com');
  expect(post).toHaveBeenCalledWith('/invitations/', { name: 'Anna', email: 'anna@example.com' }, {
    'X-Proof-Of-Work': 'signed:0'
  });
  expect(await screen.findByRole('heading')).toHaveTextContent('Kolla din mail');
  expect(screen.getByText(/anna@example.com/)).toBeInTheDocument();
});

it('asks for a real address before sending anything', async () => {
  render(Invitations);
  await fillIn('Anna', 'anna');
  expect(screen.getByRole('alert')).toHaveTextContent('Fyll i en mailadress');
  expect(post).not.toHaveBeenCalled();
});

it.each([
  [503, {}, 'Försök igen'],
  [429, {}, 'om en stund'],
  [400, { email: ['x'] }, 'Fyll i en mailadress'],
  // The bot check failed, which is not about the address.
  [400, { detail: 'x' }, 'Försök igen']
])('does not say it worked when the server answers %i %o', async (code, details, text) => {
  post.mockRejectedValue({ status: code, details });
  render(Invitations);
  await fillIn('Anna', 'anna@example.com');
  expect(await screen.findByRole('alert')).toHaveTextContent(text);
  expect(screen.getByRole('button', { name: 'Ja, maila mig inbjudningar' })).toBeInTheDocument();
});

it('saves nothing from the link until the button is pressed', async () => {
  at.page.set({ url: new URL('http://x/invitations#abc:def') });
  render(Invitations);
  const yes = await screen.findByRole('button', { name: 'Ja, det vill jag' });
  expect(screen.getByText('Maila mig från Kyrkan')).toBeInTheDocument();
  expect(post).not.toHaveBeenCalled();
  await user.click(yes);
  expect(post).toHaveBeenCalledWith('/invitations/confirm/', { token: 'abc:def' });
  expect(await screen.findByRole('heading')).toHaveTextContent('Du får inbjudningar');
});

it('offers a new link when the old one has expired', async () => {
  at.page.set({ url: new URL('http://x/invitations#abc:def') });
  post.mockRejectedValue({ status: 410 });
  render(Invitations);
  await user.click(await screen.findByRole('button', { name: 'Ja, det vill jag' }));
  await user.click(await screen.findByRole('button', { name: 'Få en ny länk' }));
  expect(screen.getByLabelText(/Mailadress/)).toBeInTheDocument();
});

it('is closed where mailouts are not allowed', async () => {
  get.mockRejectedValue({ status: 404 });
  render(Invitations);
  expect(await screen.findByText(/just nu/)).toBeInTheDocument();
  expect(screen.queryByRole('textbox')).toBeNull();
});
