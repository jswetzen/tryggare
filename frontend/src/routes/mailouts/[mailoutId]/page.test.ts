import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { addMessages, init } from 'svelte-i18n';
import { readable } from 'svelte/store';
import sv from '$lib/i18n/locales/sv.json';

vi.mock('$app/stores', () => ({ page: readable({ params: { mailoutId: 'm1' }, url: new URL('http://x/') }) }));

import Result from './+page.svelte';
import { mailoutApi, type Mailout, type Recipient } from '$lib/mailouts/mailouts';

addMessages('sv', sv);
void init({ fallbackLocale: 'sv', initialLocale: 'sv' });

const person = (name: string, status: Recipient['status'], reason = ''): Recipient => ({
  name,
  family: 'Berg',
  email: status === 'no_address' ? '' : `${name}@example.com`,
  status,
  reason
});
const mailout = (status: Mailout['status']) =>
  ({ id: 'm1', event: 'e1', event_name: 'Lägret', subject: 'Snart {event}', body: 'Hej {name}', sentence: 'Alla', status, results: {}, queued_at: '2027-01-01T10:00:00Z' }) as Mailout;

const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
const show = () => render(Result, { data: { user: { permissions: ['mailouts.add_mailout'] } } } as never);

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it('follows a mailout until it is done, then shows who missed it and why', async () => {
  const get = vi.spyOn(mailoutApi, 'get').mockResolvedValueOnce(mailout('sending')).mockResolvedValue(mailout('sent'));
  vi.spyOn(mailoutApi, 'recipients')
    .mockResolvedValueOnce([person('Eva', 'sent'), person('Ola', 'pending'), person('Pia', 'no_address')])
    .mockResolvedValue([
      person('Eva', 'sent'),
      person('Ola', 'failed', 'Nekad'),
      person('Pia', 'no_address'),
      person('Siv', 'opted_out')
    ]);
  show();
  expect(await screen.findByText('Skickar, 1 av 2')).toBeInTheDocument();
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Snart Lägret');
  await vi.advanceTimersByTimeAsync(3000);
  expect(await screen.findByText('Utskicket är klart')).toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: /misslyckat/ }));
  expect(screen.getByRole('dialog')).toHaveTextContent('Ola Berg');
  expect(screen.getByRole('dialog')).toHaveTextContent('Nekad');
  await user.click(screen.getByRole('button', { name: 'Stäng' }));
  await user.click(screen.getByRole('button', { name: /^2 går inte att nå/ }));
  expect(screen.getByRole('dialog')).toHaveTextContent(/Pia Berg.*Ingen mailadress.*Siv Berg.*Har sagt nej till utskick/);
  await vi.advanceTimersByTimeAsync(9000);
  expect(get).toHaveBeenCalledTimes(2);
});

it('asks before stopping', async () => {
  vi.spyOn(mailoutApi, 'get').mockResolvedValue(mailout('sending'));
  vi.spyOn(mailoutApi, 'recipients').mockResolvedValue([person('Ola', 'pending')]);
  const stop = vi.spyOn(mailoutApi, 'stop').mockResolvedValue(mailout('stopped'));
  show();
  await user.click(await screen.findByRole('button', { name: 'Stoppa utskicket' }));
  expect(stop).not.toHaveBeenCalled();
  await user.click(screen.getByRole('button', { name: 'Ja, stoppa' }));
  expect(stop).toHaveBeenCalledWith('m1');
});

it('does not show captured mail as sent', async () => {
  vi.spyOn(mailoutApi, 'get').mockResolvedValue(mailout('sent'));
  vi.spyOn(mailoutApi, 'recipients').mockResolvedValue([person('Eva', 'captured'), person('Ola', 'captured')]);
  show();
  expect(await screen.findByRole('button', { name: /^2 fångade, inte skickade/ })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /^0 skickade/ })).toBeInTheDocument();
});
