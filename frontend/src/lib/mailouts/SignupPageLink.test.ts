import { expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { addMessages, init } from 'svelte-i18n';
import sv from '$lib/i18n/locales/sv.json';
import SignupPageLink from './SignupPageLink.svelte';
import { mailoutApi } from './mailouts';

addMessages('sv', sv);
void init({ fallbackLocale: 'sv', initialLocale: 'sv' });

it('gives the link to share, with its QR code', async () => {
  vi.spyOn(mailoutApi, 'signupPage').mockResolvedValue({ url: 'https://t.example/invitations', qr: 'data:image/png;base64,AA' });
  render(SignupPageLink);
  await userEvent.click(await screen.findByText('Låt fler få inbjudningar'));
  expect(screen.getByLabelText('Länk att dela')).toHaveValue('https://t.example/invitations');
  expect(screen.getByRole('img', { name: /QR-kod/ })).toBeInTheDocument();
});

it('is not there where mailouts are not allowed', async () => {
  const asked = vi.spyOn(mailoutApi, 'signupPage').mockResolvedValue({ url: null, qr: null });
  render(SignupPageLink);
  await vi.waitFor(() => expect(asked).toHaveBeenCalled());
  expect(screen.queryByText('Låt fler få inbjudningar')).toBeNull();
});
