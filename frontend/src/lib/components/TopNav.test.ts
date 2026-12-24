import { describe, it, expect, vi } from 'vitest';
import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { readable } from 'svelte/store';

vi.mock('$app/stores', () => ({ page: readable({ url: new URL('http://x/reports') }) }));
vi.mock('$app/navigation', () => ({ goto: vi.fn() }));
vi.mock('svelte-i18n', async () => {
  const { readable, writable } = await import('svelte/store');
  const en = (await import('$lib/i18n/locales/en.json')).default;
  const lookup = (key: string) =>
    key.split('.').reduce<unknown>((node, part) => (node as Record<string, unknown>)?.[part], en) ?? key;
  return { t: readable(lookup), locale: writable('en') };
});

import TopNav from './TopNav.svelte';
import { menuFor } from '$lib/nav/menu';

const coordinator = {
  is_staff: false,
  permissions: ['registrations.view_paymentevent', 'reports.view_eventreport', 'imports.view_importsource']
};

async function openPhoneMenu(user: Parameters<typeof menuFor>[0]) {
  render(TopNav, { menu: menuFor(user) });
  await userEvent.click(screen.getByRole('button', { name: 'Open main menu' }));
}

describe('TopNav on a phone', () => {
  it('unfolds the current group, and one other at a time', async () => {
    await openPhoneMenu(coordinator);
    const events = screen.getByRole('group', { name: 'Events' });
    expect(within(events).getByRole('link', { name: 'Reports' }).getAttribute('aria-current')).toBe('page');

    await userEvent.click(screen.getByRole('button', { name: 'On site' }));
    expect(within(screen.getByRole('group', { name: 'On site' })).getAllByRole('link')).toHaveLength(4);
    expect(screen.queryByRole('group', { name: 'Events' })).toBeNull();
  });

  it('skips the group level for someone with a single group', async () => {
    await openPhoneMenu({ is_staff: false, permissions: [] });
    expect(screen.queryByRole('button', { name: 'On site' })).toBeNull();
    // Once in the desktop bar and once in the phone menu.
    expect(screen.getAllByRole('link', { name: 'Check-Out' })).toHaveLength(2);
  });
});
