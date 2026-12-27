import { beforeEach, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { addMessages, init } from 'svelte-i18n';
import { readable } from 'svelte/store';
import sv from '$lib/i18n/locales/sv.json';

vi.mock('$app/stores', () => ({ page: readable({ params: { token: 'abc.def' }, url: new URL('http://x/') }) }));

import Unsubscribe from './+page.svelte';
import { apiClient } from '$lib/api/client';

addMessages('sv', sv);
void init({ fallbackLocale: 'sv', initialLocale: 'sv' });

const user = userEvent.setup();
let get: ReturnType<typeof vi.spyOn>;
let post: ReturnType<typeof vi.spyOn>;

beforeEach(() => {
  get = vi.spyOn(apiClient, 'get').mockResolvedValue({ opted_out: false });
  post = vi.spyOn(apiClient, 'post').mockResolvedValue({});
});

it('changes nothing until the button is pressed, and can be undone', async () => {
  render(Unsubscribe);
  const stop = await screen.findByRole('button', { name: 'Sluta skicka utskick' });
  expect(post).not.toHaveBeenCalled();
  await user.click(stop);
  expect(post).toHaveBeenLastCalledWith('/unsubscribe/abc.def/', { opted_out: true });
  expect(await screen.findByRole('heading')).toHaveTextContent('Du får inga fler utskick');
  await user.click(screen.getByRole('button', { name: /Ångra/ }));
  expect(post).toHaveBeenLastCalledWith('/unsubscribe/abc.def/', { opted_out: false });
  expect(await screen.findByText(/Du får utskick igen/)).toBeInTheDocument();
});

it('does not say it worked when it did not', async () => {
  post.mockRejectedValue({ status: 500 });
  render(Unsubscribe);
  await user.click(await screen.findByRole('button', { name: 'Sluta skicka utskick' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Försök igen');
  expect(screen.getByRole('heading')).toHaveTextContent('Vill du inte ha fler utskick?');
});

it('explains a broken link', async () => {
  get.mockRejectedValue({ status: 404 });
  render(Unsubscribe);
  expect(await screen.findByRole('alert')).toHaveTextContent('Länken fungerar inte');
  expect(screen.queryByRole('button')).toBeNull();
});
